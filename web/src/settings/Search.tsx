import { Num, P, Sec, Spec, TestRow } from "./ui";

const RESULTS: Spec = ["search_results", "Results per search", "How many hits a web search gives the agent.", 1, 20, 1];

export default function Search({ p }: { p: P }) {
  return <Sec name="Web search">
    <div className="grid2"><Num p={p} spec={RESULTS} /></div>
    <TestRow what="search" title="Test search" desc="Run one query against the local SearXNG." />
  </Sec>;
}
