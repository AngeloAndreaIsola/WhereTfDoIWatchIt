"""identity_revisions_available() must answer exactly as stock table_names() did.

Every relation is synthetic and uniquely named; the model's table identifier is
patched to point at it, so the canonical revision table is never altered.
"""

import uuid
from unittest import skipUnless
from unittest.mock import PropertyMock, patch

import django
from django.db import DatabaseError, OperationalError, connection, connections, transaction
from django.db.backends.postgresql.introspection import DatabaseIntrospection
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from tracker.models import MovieIdentityRevision
from tracker.services.identity_revisions import identity_revisions_available


AUDITED = django.VERSION == (5, 2, 20, "final", 0)


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def run(sql, params=None, using=None):
    with (using or connection).cursor() as cursor:
        cursor.execute(sql, params)


def patched_table(name):
    return patch.object(MovieIdentityRevision._meta, "db_table", name)


@skipUnless(connection.vendor == "postgresql", "PostgreSQL catalog semantics")
class IdentityRevisionMembershipTests(TransactionTestCase):
    def setUp(self):
        token = uuid.uuid4().hex[:10]
        self.token = token
        self.table = f"idm_{token}"
        self.first = f"idm_first_{token}"
        self.second = f"idm_second_{token}"
        with connection.cursor() as cursor:
            cursor.execute("SHOW search_path")
            self.search_path = cursor.fetchone()[0]
        self.addCleanup(self.drop_fixtures)
        run(f"CREATE SCHEMA {self.first}")
        run(f"CREATE SCHEMA {self.second}")
        self.set_path(f"{self.first}, {self.second}, public")

    def drop_fixtures(self):
        self.set_path(self.search_path)
        run(f"DROP SCHEMA IF EXISTS {self.first} CASCADE")
        run(f"DROP SCHEMA IF EXISTS {self.second} CASCADE")

    def set_path(self, path):
        run("SELECT pg_catalog.set_config('search_path', %s, false)", [path])

    def assert_membership(self, expected, name=None):
        name = self.table if name is None else name
        with patched_table(name):
            original = name in connection.introspection.table_names()
            current = identity_revisions_available()
        self.assertIs(original, expected, f"stock table_names() for {name!r}")
        self.assertIs(current, expected, f"identity_revisions_available() for {name!r}")

    @skipUnless(AUDITED, "single-query path requires the audited Django 5.2.20")
    def test_stock_backend_uses_one_fresh_parameterized_exists(self):
        self.assertIs(type(connection.introspection), DatabaseIntrospection)
        self.assertFalse(connection.in_atomic_block)
        with patched_table(self.table), \
                patch.object(connection.introspection, "table_names", side_effect=AssertionError), \
                CaptureQueriesContext(connection) as queries:
            self.assertIs(identity_revisions_available(), False)
            run(f"CREATE TABLE {self.table} (id int)")
            self.assertIs(identity_revisions_available(), True)
            run(f"DROP TABLE {self.table}")
            self.assertIs(identity_revisions_available(), False)
        checks = [q["sql"] for q in queries if "SELECT EXISTS" in q["sql"]]
        self.assertEqual(len(checks), 3)
        self.assertEqual(len(queries), 5)  # three checks plus the two DDL statements

    def test_relation_kinds(self):
        t = self.token
        run(f"CREATE TABLE plain_{t} (id int)")
        run(f"CREATE TABLE parent_{t} (id int) PARTITION BY RANGE (id)")
        run(f"CREATE TABLE leaf_{t} PARTITION OF parent_{t} FOR VALUES FROM (0) TO (10)")
        run(f"CREATE TABLE sub_{t} PARTITION OF parent_{t} FOR VALUES FROM (10) TO (20) "
            "PARTITION BY RANGE (id)")
        run(f"CREATE TABLE base_{t} (id int)")
        run(f"CREATE TABLE child_{t} () INHERITS (base_{t})")
        run(f"CREATE VIEW view_{t} AS SELECT 1 AS id")
        run(f"CREATE MATERIALIZED VIEW matview_{t} AS SELECT 1 AS id")
        run(f"CREATE SEQUENCE sequence_{t}")
        run(f"CREATE INDEX index_{t} ON plain_{t} (id)")
        run(f"CREATE TYPE composite_{t} AS (id int)")
        for kind, expected in (
            ("plain", True), ("parent", True), ("leaf", False), ("sub", False),
            ("base", True), ("child", True), ("view", False), ("matview", False),
            ("sequence", False), ("index", False), ("composite", False), ("absent", False),
        ):
            with self.subTest(kind=kind):
                self.assert_membership(expected, f"{kind}_{t}")

    def test_foreign_table(self):
        # Rolled back, so the wrapper and server never outlive the test.
        with transaction.atomic():
            try:
                with transaction.atomic():
                    run(f"CREATE FOREIGN DATA WRAPPER fdw_{self.token}")
            except DatabaseError as exc:
                self.skipTest(f"cannot create a foreign data wrapper: {exc}")
            run(f"CREATE SERVER server_{self.token} FOREIGN DATA WRAPPER fdw_{self.token}")
            run(f"CREATE FOREIGN TABLE {self.table} (id int) SERVER server_{self.token}")
            self.assert_membership(True)
            transaction.set_rollback(True)
        self.assert_membership(False)

    def test_temporary_relations_and_shadowing(self):
        self.addCleanup(run, f"DROP VIEW IF EXISTS pg_temp.{self.table}")
        run(f"CREATE TEMPORARY TABLE {self.table} (id int)")
        self.assert_membership(True)
        run(f"DROP TABLE pg_temp.{self.table}")
        run(f"CREATE TABLE {self.first}.{self.table} (id int)")
        run(f"CREATE TEMPORARY VIEW {self.table} AS SELECT 1 AS id")
        self.assert_membership(False)

    def test_other_session_temporary_table_invisible(self):
        other = connections.create_connection("default")
        self.addCleanup(other.close)
        run(f"CREATE TEMP TABLE {self.table} (id int)", using=other)
        self.assertIn(self.table, other.introspection.table_names())
        self.assert_membership(False)

    def test_multibyte_name_boundary(self):
        name = "é" * 31 + "a"
        run(f"CREATE TABLE {quoted(name)} (id int)")
        self.assert_membership(True, name)
        self.assert_membership(False, name + "é")

    def test_schema_visibility_through_raw_and_server_function_search_path(self):
        run(f"CREATE FUNCTION {self.first}.set_path(path text) RETURNS text LANGUAGE sql "
            "AS $$ SELECT pg_catalog.set_config('search_path', path, false) $$")
        run(f"CREATE VIEW {self.first}.{self.table} AS SELECT 1 AS id")
        run(f"CREATE TABLE {self.second}.{self.table} (id int)")
        cases = (
            (f"{self.first}, {self.second}", False),  # view shadows table
            (f"{self.second}, {self.first}", True),   # table shadows view
            ("public", False),
            (self.second, True),
        )
        for path, expected in cases:
            with self.subTest(via="raw", path=path):
                connection.connection.execute(f"SET search_path TO {path}")
                self.assert_membership(expected)
            with self.subTest(via="function", path=path):
                run(f"SELECT {self.first}.set_path(%s)", [path])
                self.assert_membership(expected)

    def test_system_schemas(self):
        self.assert_membership(False, "pg_class")
        self.assert_membership(False, "sql_features")
        self.set_path("information_schema, public")
        self.assert_membership(True, "sql_features")

    def test_ignored_tables(self):
        run(f"CREATE TABLE {self.table} (id int)")
        with patch.object(connection.introspection, "ignored_tables", [self.table]):
            self.assert_membership(False)
        self.assert_membership(True)

    def test_name_case_length_and_quoting(self):
        mixed = f"IdM_{self.token}"
        run(f"CREATE TABLE {quoted(mixed)} (id int)")
        self.assert_membership(True, mixed)
        self.assert_membership(False, mixed.lower())
        self.assert_membership(False, mixed.upper())

        longest = self.table.ljust(63, "x")
        run(f"CREATE TABLE {longest} (id int)")
        self.assert_membership(True, longest)
        self.assert_membership(False, longest + "x")
        self.assert_membership(False, longest[:-1])

        odd = f"o'd%s \"{self.token}"
        run(f"CREATE TABLE {quoted(odd)} (id int)")
        self.assert_membership(True, odd)
        self.assert_membership(False, f"%{self.token}")

    def test_rollback_and_savepoints(self):
        with transaction.atomic():
            run(f"CREATE TABLE {self.table} (id int)")
            self.assert_membership(True)
            transaction.set_rollback(True)
        self.assert_membership(False)

        with transaction.atomic():
            savepoint = transaction.savepoint()
            run(f"CREATE TABLE {self.table} (id int)")
            self.assert_membership(True)
            transaction.savepoint_rollback(savepoint)
            self.assert_membership(False)

            run(f"CREATE TABLE {self.table} (id int)")
            savepoint = transaction.savepoint()
            run(f"DROP TABLE {self.table}")
            self.assert_membership(False)
            transaction.savepoint_rollback(savepoint)
            self.assert_membership(True)

    def test_separately_committed_ddl_and_reconnection(self):
        other = connections.create_connection("default")
        self.addCleanup(other.close)
        qualified = f"{self.first}.{self.table}"

        self.assert_membership(False)
        other.set_autocommit(False)
        run(f"CREATE TABLE {qualified} (id int)", using=other)
        self.assert_membership(False)
        other.commit()
        self.assert_membership(True)
        run(f"DROP TABLE {qualified}", using=other)
        other.commit()
        self.assert_membership(False)
        run(f"CREATE TABLE {qualified} (id int)", using=other)
        other.commit()

        connection.close()
        self.assert_membership(False)  # the new session has the default search_path
        self.set_path(self.first)
        self.assert_membership(True)

    def test_restricted_role(self):
        role = f"idm_role_{self.token}"
        run(f"CREATE TABLE {self.first}.{self.table} (id int)")
        # Role creation and SET LOCAL ROLE are both undone by the rollback.
        with transaction.atomic():
            try:
                with transaction.atomic():
                    run(f"CREATE ROLE {role} NOLOGIN")
                    run(f"SET LOCAL ROLE {role}")
            except DatabaseError as exc:
                self.skipTest(f"cannot create or assume a test role: {exc}")
            self.assert_membership(False)  # no schema USAGE
            run("RESET ROLE")
            run(f"GRANT USAGE ON SCHEMA {self.first} TO {role}")
            run(f"SET LOCAL ROLE {role}")
            self.assert_membership(True)  # visibility does not require SELECT
            transaction.set_rollback(True)

    def test_unsupported_conditions_use_table_names(self):
        class CustomIntrospection(DatabaseIntrospection):
            pass

        database = connections["default"]
        conditions = {
            "vendor": lambda: patch.object(database, "vendor", "sqlite"),
            "version": lambda: patch.object(django, "VERSION", (5, 2, 19, "final", 0)),
            "subclass": lambda: patch.object(database, "introspection", CustomIntrospection(database)),
            "ignored": lambda: patch.object(database.introspection, "ignored_tables", [self.table]),
        }
        for label, condition in conditions.items():
            for names, expected in (([self.table], True), ([], False)):
                with self.subTest(condition=label, expected=expected), patched_table(self.table), \
                        condition(), \
                        patch.object(database.introspection, "table_names", return_value=names) as listing, \
                        CaptureQueriesContext(connection) as queries:
                    self.assertIs(identity_revisions_available(), expected)
                    listing.assert_called_once_with()
                    self.assertEqual(len(queries), 0)
            with self.subTest(condition=label, error=True), patched_table(self.table), condition(), \
                    patch.object(database.introspection, "table_names", side_effect=OperationalError("boom")):
                with self.assertRaisesMessage(OperationalError, "boom"):
                    identity_revisions_available()

    @skipUnless(AUDITED, "version guard requires audited Django 5.2.20")
    def test_server_version_eligibility_and_no_extra_sql(self):
        run(f"CREATE TABLE {self.table} (id int)")
        info_type = type(connection.connection.info)
        for version, optimized in (
            (150000, False), (159999, False), (160000, True),
            (160012, True), (169999, True), (170000, False),
            (None, False), (0, False), ("160000", False),
            (160000.0, False), (True, False),
        ):
            with self.subTest(version=version), patched_table(self.table), \
                    patch.object(info_type, "server_version", new_callable=PropertyMock,
                                 return_value=version), \
                    patch.object(connection.introspection, "table_names",
                                 wraps=connection.introspection.table_names) as listing, \
                    CaptureQueriesContext(connection) as queries:
                self.assertIs(identity_revisions_available(), True)
                self.assertEqual(len(queries), 1)
                self.assertEqual("SELECT EXISTS" in queries[0]["sql"], optimized)
                self.assertEqual(listing.call_count, 0 if optimized else 1)

    @skipUnless(AUDITED, "version guard requires audited Django 5.2.20")
    def test_missing_metadata_falls_back(self):
        run(f"CREATE TABLE {self.table} (id int)")
        info_type = type(connection.connection.info)
        with patched_table(self.table), \
                patch.object(info_type, "server_version", new_callable=PropertyMock,
                             side_effect=AttributeError("server_version unavailable")), \
                patch.object(connection.introspection, "table_names",
                             wraps=connection.introspection.table_names) as listing, \
                CaptureQueriesContext(connection) as queries:
            self.assertIs(identity_revisions_available(), True)
            listing.assert_called_once_with()
            self.assertEqual(len(queries), 1)
            self.assertNotIn("SELECT EXISTS", queries[0]["sql"])

    @skipUnless(AUDITED, "version guard requires audited Django 5.2.20")
    def test_version_read_again_after_reconnect(self):
        run(f"CREATE TABLE {self.first}.{self.table} (id int)")
        prior = None
        for version, optimized in ((160012, True), (170000, False), (160012, True)):
            connection.close()
            self.set_path(f"{self.first}, {self.second}, public")
            raw = connection.connection
            self.assertIsNot(raw, prior)
            prior = raw
            with self.subTest(version=version), patched_table(self.table), \
                    patch.object(type(raw.info), "server_version", new_callable=PropertyMock,
                                 return_value=version), \
                    patch.object(connection.introspection, "table_names",
                                 wraps=connection.introspection.table_names) as listing, \
                    CaptureQueriesContext(connection) as queries:
                self.assertIs(identity_revisions_available(), True)
                self.assertEqual(len(queries), 1)
                self.assertEqual("SELECT EXISTS" in queries[0]["sql"], optimized)
                self.assertEqual(listing.call_count, 0 if optimized else 1)

    @skipUnless(AUDITED, "version guard requires audited Django 5.2.20")
    def test_metadata_connection_error_is_not_swallowed(self):
        info_type = type(connection.connection.info)
        with patched_table(self.table), \
                patch.object(info_type, "server_version", new_callable=PropertyMock,
                             side_effect=OperationalError("version metadata failure")), \
                patch.object(connection.introspection, "table_names", side_effect=AssertionError):
            with self.assertRaisesMessage(OperationalError, "version metadata failure"):
                identity_revisions_available()

    def test_database_errors_propagate(self):
        with transaction.atomic():
            with self.assertRaises(DatabaseError):
                run("SELECT 1 / 0")
            # The transaction is now aborted; the check must not report False.
            with patched_table(self.table), self.assertRaises(DatabaseError):
                identity_revisions_available()
            transaction.set_rollback(True)
