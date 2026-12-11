import Dialog, { X } from "./Dialog";
import { Button, IconButton } from "./ui";
import { FileActions, FileBody, PathTitle, useFileText } from "./FileView";

// the file dialog: what a narrow window shows instead of the right column's file pane. Like the pane it reads again whenever rev (the chat's file list) changes, so it follows what a run writes
export default function Preview({ name, url, rev, onClose }: { name: string; url: string; rev: unknown; onClose: () => void }) {
  const { text, ver } = useFileText(name, url, rev);
  const base = name.slice(name.lastIndexOf("/") + 1);
  return (
    <Dialog label={name} className="preview" onClose={onClose}>{close => <>
        <div className="hbar lg">
          <PathTitle path={name} as="h1" />
          <FileActions text={text} url={url} />
          <Button href={url} download={base}>Download</Button>
          <span className="vsep" /><IconButton label="Close" onClick={close}><X /></IconButton></div>
        <FileBody name={name} url={url} text={text} ver={ver} />
    </>}</Dialog>
  );
}
