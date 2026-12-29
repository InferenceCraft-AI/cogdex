import { Icon } from "./Icon";

export function DropOverlay() {
  return (
    <div
      role="status"
      className="pointer-events-none fixed inset-0 z-[190] flex items-center justify-center bg-background/80 p-6"
    >
      <div className="flex flex-col items-center gap-3 rounded-[10px] border-2 border-dashed border-primary bg-surface-container-lowest px-12 py-10">
        <Icon name="note_add" className="text-[36px] text-primary" />
        <p className="text-base font-semibold">Drop to add to Cogdex</p>
        <p className="text-[13px] text-on-surface-variant">Your originals stay where they are.</p>
      </div>
    </div>
  );
}
