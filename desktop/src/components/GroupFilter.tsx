import type { DocGroup } from "../labels";

export type GroupCount = DocGroup & { count: number };

type Props = {
  groups: GroupCount[];
  total: number;
  /** The chosen group's id, or null for every document. */
  selected: string | null;
  onSelect: (id: string | null) => void;
};

export function GroupFilter({ groups, total, selected, onSelect }: Props) {
  const chips = [{ id: null, label: "All", count: total }, ...groups];
  return (
    <div role="group" aria-label="Show one kind of document" className="-mt-2 flex flex-wrap gap-1.5">
      {chips.map((chip) => {
        const on = chip.id === selected;
        return (
          <button
            key={chip.id ?? "all"}
            type="button"
            aria-pressed={on}
            onClick={() => onSelect(chip.id)}
            className={`rounded-full border px-3 py-1 text-[12.5px] transition ${
              on
                ? "border-primary bg-primary-soft font-semibold text-primary"
                : "border-outline-variant text-on-surface-variant hover:border-primary hover:text-primary"
            }`}
          >
            {chip.label} <span className="opacity-70">{chip.count}</span>
          </button>
        );
      })}
    </div>
  );
}
