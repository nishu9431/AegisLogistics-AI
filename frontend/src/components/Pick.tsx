/** A labelled drop-down list. */
export function Pick({ label, value, options, all, onChange }: {
  label: string; value: string; options: [string, string][]; all?: string; onChange: (value: string) => void;
}) {
  return (
    <label className="block text-sm font-medium">
      {label}
      <select
        className="mt-1 block w-full rounded-md border border-line bg-card px-2 py-2 font-normal"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {all && <option value="">{all}</option>}
        {options.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      </select>
    </label>
  );
}
