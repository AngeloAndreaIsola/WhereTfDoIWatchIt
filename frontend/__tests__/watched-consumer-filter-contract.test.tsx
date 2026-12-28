import React from "react";
import {act, cleanup, fireEvent, render, screen, waitFor} from "@testing-library/react";
import {afterEach,beforeEach,describe,expect,it,vi} from "vitest";
import WatchedPage from "@/app/watched/page";
let query=new URLSearchParams();
const router={replace:vi.fn(),push:vi.fn(),back:vi.fn()};
vi.mock("next/navigation",()=>({useSearchParams:()=>query,useRouter:()=>router}));
vi.mock("next/link",()=>({default:({href,children,...props}:{href:string;children:React.ReactNode;[key:string]:unknown})=>React.createElement("a",{href,...props},children)}));
vi.mock("@/components/CurrentLocationProvider",()=>({useCurrentLocation:()=>({currentCountry:"US",selectedCountry:"US",loading:false,error:null,setCurrentCountry:vi.fn()})}));
let reports:URLSearchParams[];
const search=()=>screen.getByPlaceholderText("Search by title...");
const stage=(s:string)=>fireEvent.change(search(),{target:{value:s}});
const apply=()=>fireEvent.click(screen.getByRole("button",{name:"Apply filters"}));
const reset=()=>fireEvent.click(screen.getByRole("button",{name:/^Reset(?: filters)?$/i}));
const start=(s:string)=>{query=new URLSearchParams(s);return render(<WatchedPage/>)};
function observe(v:ReturnType<typeof render>, s:string){query=new URLSearchParams(s);v.rerender(<WatchedPage/>)}
const target=()=>new URL(String(router.replace.mock.calls.at(-1)?.[0]),"http://localhost").searchParams;
function commit(v:ReturnType<typeof render>){observe(v,target().toString());}
const last=()=>reports[reports.length-1];
async function row(s:string){expect(await screen.findByText(s)).toBeInTheDocument();await act(async()=>{});}
function assertReport(q:string,p:number){expect(last().get("q")||"").toBe(q);expect(last().get("page")).toBe(String(p));expect(last().get("page_size")).toBe("24");expect(last().get("current_country")).toBe("US");expect(last().has("watched")).toBe(false);}
beforeEach(()=>{query=new URLSearchParams();reports=[];router.replace.mockReset();router.push.mockReset();vi.stubGlobal("fetch",vi.fn(async(input:RequestInfo|URL)=>{const u=new URL(String(input),"http://localhost");if(u.pathname==="/api/watched/report/"){reports.push(u.searchParams);const page=Number(u.searchParams.get("page")||"1");const title=`${u.searchParams.get("q")||"none"}-${page}`;return Response.json({report:[{movie:{tmdb_id:page,title,year:2021,content_type:"movie",poster_path:"/synthetic.jpg"},is_watched:true,user_data:{is_watched:true,rating:8,review:"",watched_date:"2024-01-01"},watch_count:1,last_watched_at:"2024-01-01"}],pagination:{count:120,page,page_size:24,total_pages:5,has_next:page<5,has_previous:page>1},summary:{total_movies:120,available_movies:0,unavailable_movies:120,needs_recheck_movies:0,countries:[],services:[]}});}if(u.pathname==="/api/providers/")return Response.json([]);if(u.pathname==="/api/preferences/")return Response.json({vpn_enabled:false,current_country:"US",audio_languages:[],subtitle_languages:[]});return Response.json({results:[]});}));});
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});
describe("C93 Watched consumer real FilterBar preservation",()=>{
 it("WATCHED-C01 staged search, Apply and active Reset retain duplicate foreign pairs and watched-only API",async()=>{const v=start("q=A&page=2&tag=x&tag=y");await row("A-2");assertReport("A",2);expect(screen.queryByLabelText("Watched status")).not.toBeInTheDocument();stage("B");expect(reports).toHaveLength(1);expect(router.replace).not.toHaveBeenCalled();apply();await row("B-1");assertReport("B",1);expect(target().getAll("tag")).toEqual(["x","y"]);expect(target().has("page")).toBe(false);commit(v);await act(async()=>{});expect(reports).toHaveLength(2);stage("Draft");reset();await row("none-1");assertReport("",1);expect(target().getAll("tag")).toEqual(["x","y"]);expect(target().has("q")).toBe(false);expect(router.replace.mock.calls.at(-1)?.[1]).toEqual({scroll:false});commit(v);await act(async()=>{});assertReport("",1);expect(reports.slice(2).every(r=>(r.get("q")||"")===""&&r.get("page")==="1"&&!r.has("watched"))).toBe(true);expect(router.push).not.toHaveBeenCalled(); /* Existing Watched may refetch equivalent reset state on committed observation (attempt3 observed one extra request); this control preserves watched-only mapping, not a new Watched no-duplicate contract. */});
 it("WATCHED-C02 staged-only Reset on default applied page3 preserves route",async()=>{const v=start("page=3&tag=x");await row("none-3");stage("Draft");observe(v,"page=3&tag=z");await act(async()=>{});expect(search()).toHaveValue("Draft");reset();expect(search()).toHaveValue("");assertReport("",3);expect(reports).toHaveLength(1);expect(router.replace).not.toHaveBeenCalled();});
 it("WATCHED-C03 genuine observed filters reseed, page-only observations retain draft",async()=>{const v=start("q=A&page=2&tag=x");await row("A-2");stage("Draft");observe(v,"q=A&page=3&tag=z");await row("A-3");expect(search()).toHaveValue("Draft");observe(v,"q=B&page=4&tag=z");await row("B-4");expect(search()).toHaveValue("B");assertReport("B",4);expect(reports).toHaveLength(3);expect(router.replace).not.toHaveBeenCalled();});
 it("WATCHED-C03 legacy watched key cleaned without losing tag duplicates; rating alias typed",async()=>{const v=start("q=A&page=2&watched=unwatched&sort=rating&tag=x&tag=y");await waitFor(()=>expect(router.replace).toHaveBeenCalled());expect(target().has("watched")).toBe(false);expect(target().getAll("tag")).toEqual(["x","y"]);commit(v);await row("A-2");assertReport("A",2);expect(last().get("sort_by")).toBe("watched_rating_desc");expect(reports.every(r=>!r.has("watched"))).toBe(true);});
});
