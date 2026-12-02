import type { Kind } from "./api";
import { settingsTo } from "./route";

const CAUSE: Record<Exclude<Kind, "" | "key">, string> = {
  quota: "Wait, or pick another model in the model picker.", overloaded: "The provider is overloaded. Retry in a minute.",
  model: "Unknown model. Pick another in the model picker.", network: "Can't reach the provider. Check your connection.",
};

// the one muted line under a provider's error message: what to do about it, by the HTTP status the backend saw (llm.kind); nothing for an error without a kind
export const Cause = ({ kind }: { kind?: Kind }) => !kind ? null : <span className="muted cause">{kind === "key"
  ? <>The key was refused. Check it in <a href="#settings/providers" onClick={e => { e.preventDefault(); settingsTo("providers"); }}>Settings &gt; Providers</a>.</> : CAUSE[kind]}</span>;
