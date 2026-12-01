import Sources from "./Sources";
import { LaunchBtn, Num, P, Row, Sec, Spec, TestRow } from "./ui";

const RESULTS: Spec = ["search_results", "Results per search", "How many hits a web search gives the agent.", 1, 20, 1];

export default function Search({ p }: { p: P }) {
  return <>
  <Sec name="Web search">
    <div className="grid2"><Num p={p} spec={RESULTS} /></div>
    <Row title="Search engine" desc={p.s.searxng === "up" ? "SearXNG is running." : "SearXNG is stopped."} err={p.launch.errKey.startsWith("sx:") ? p.launch.err : undefined}>
      <LaunchBtn label={p.s.searxng === "up" ? "Stop search engine" : "Start search engine"} stop={p.s.searxng === "up"} busy={!!p.launch.pend?.startsWith("sx:")} onClick={() => p.launch.searx(p.s.searxng !== "up")} /></Row>
    <TestRow what="search" title="Test search" desc="Run one query against the local SearXNG." />
  </Sec>
  <Sources />
  </>;
}
