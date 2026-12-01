import { Md } from "./md";
import Dialog, { CopyBtn, OpenOut, X } from "./Dialog";
import { openOS } from "./api";
import { IconButton } from "./ui";

export const IMG = /\.(png|jpe?g|gif|webp|svg|ico|bmp|avif)$/i;  // shown as <img>: openFile skips fetching their text

// html runs sandboxed (no access to this page or its API), md is rendered, anything else shown as text
export default function Preview({ name, url, text, onClose }: { name: string; url: string; text: string | null; onClose: () => void }) {
  return (
    <Dialog label={name} className="preview" onClose={onClose}>
      <div>
        <div className="row"><h1 style={{ overflowWrap: "anywhere" }}>{name}</h1>
          {text != null && <CopyBtn text={text} label="Copy file" />}
          <IconButton label="Open with the default app" onClick={() => openOS(url)}><OpenOut /></IconButton>
          <a className="btn secondary" href={url} download={name.split("/").pop()}>Download</a><IconButton label="Close" onClick={onClose}><X /></IconButton></div>
        <div className="pvbody">
          {/\.html?$/i.test(name) ? <iframe sandbox="allow-scripts" src={url} />
            : IMG.test(name) ? <img src={url} alt={name} />
            : text == null ? <p className="muted">No preview for this file (binary or over 2 MB).</p>
            : /\.md$/i.test(name) ? <div className="md"><Md text={text} /></div>
            : <pre className="code"><code>{text}</code></pre>}
        </div>
      </div>
    </Dialog>
  );
}
