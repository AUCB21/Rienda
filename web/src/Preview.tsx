import { useEffect, useState } from "react";
import Dialog, { CopyBtn, OpenOut, X } from "./Dialog";
import { openOS, readText } from "./api";
import { Button, IconButton } from "./ui";
import { FileBody, needsText } from "./FileView";

// the file dialog: what a narrow window shows instead of the right column's file pane. Like the pane it reads again whenever rev (the chat's file list) changes, so it follows what a run writes
export default function Preview({ name, url, rev, onClose }: { name: string; url: string; rev: unknown; onClose: () => void }) {
  const [text, setText] = useState<string | null>();  // undefined: loading
  const [seen, setSeen] = useState({ rev, ver: 0 });
  if (seen.rev !== rev) setSeen({ rev, ver: seen.ver + 1 });
  useEffect(() => {
    let on = true;
    if (needsText(name)) readText(url).then(t => on && setText(t), () => on && setText(null));
    return () => { on = false; };
  }, [name, url, rev]);
  const dir = name.slice(0, name.lastIndexOf("/") + 1), base = name.slice(dir.length);
  return (
    <Dialog label={name} className="preview" onClose={onClose}>{close => <>
        <div className="hbar lg">
          <h1 className="path" title={name}><bdi><span className="path-dir">{dir}</span>{base}</bdi></h1>
          {text != null && <CopyBtn text={text} label="Copy file" />}
          <IconButton label="Open with the default app" onClick={() => openOS(url)}><OpenOut /></IconButton>
          <Button href={url} download={base}>Download</Button>
          <span className="vsep" /><IconButton label="Close" onClick={close}><X /></IconButton></div>
        <FileBody name={name} url={url} text={text} ver={seen.ver} />
    </>}</Dialog>
  );
}
