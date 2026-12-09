import { searxState } from "../api";
import Sources from "./Sources";
import { LaunchBtn, Num, P, Row, Sec, Spec, TestRow } from "./ui";

const RESULTS: Spec = ["search_results", "Results per search", "How many hits a web search gives the agent.", 1, 20, 1];

export default function Search({ p }: { p: P }) {
  const sx = searxState(p.s, p.launch);
  return <>
  <Sec name="Web search">
    <div className="grid2"><Num p={p} spec={RESULTS} /></div>
    <Row title="Search engine" desc={`SearXNG is ${sx.word}.`} err={sx.err || undefined}>
      <LaunchBtn label={sx.label} stop={sx.up} busy={sx.busy} onClick={sx.toggle} /></Row>
    <TestRow what="search" title="Test search" desc="Run one query against the local SearXNG." />
  </Sec>
  <Sources />
  </>;
}
