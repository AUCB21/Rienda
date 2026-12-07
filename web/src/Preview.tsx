import Dialog, { CopyBtn, OpenOut, X } from "./Dialog";
import { openOS } from "./api";
import { Button, IconButton } from "./ui";
import { FileBody } from "./FileView";

// the file dialog: what a narrow window shows instead of the right column's file pane
export default function Preview({ name, url, text, onClose }: { name: string; url: string; text: string | null; onClose: () => void }) {
  const dir = name.slice(0, name.lastIndexOf("/") + 1), base = name.slice(dir.length);
  return (
    <Dialog label={name} className="preview" onClose={onClose}>{close => <>
        <div className="hbar lg">
          <h1 className="path" title={name}><bdi><span className="path-dir">{dir}</span>{base}</bdi></h1>
          {text != null && <CopyBtn text={text} label="Copy file" />}
          <IconButton label="Open with the default app" onClick={() => openOS(url)}><OpenOut /></IconButton>
          <Button href={url} download={base}>Download</Button>
          <span className="vsep" /><IconButton label="Close" onClick={close}><X /></IconButton></div>
        <FileBody name={name} url={url} text={text} />
    </>}</Dialog>
  );
}
