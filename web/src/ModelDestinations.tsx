import { destination, type Settings } from "./api";
import "./destinations.css";

export function ModelDestinations({
  settings,
  mode,
}: {
  settings: Settings;
  mode: string;
}) {
  const groups = new Map<string, { roles: string[]; label: string }>();
  for (const [role, profile] of Object.entries(settings.profiles)) {
    if (!profile.enabled) continue;
    if (mode === "Fix it now" && role !== "Remediation") continue;
    if (mode === "Solo" && role !== "QA") continue;
    if (mode === "Standard" && role === "Remediation") continue;
    const model = profile.model || settings.model;
    const effort = profile.effort || settings.effort;
    const key = JSON.stringify([model, effort]);
    const entry = groups.get(key) ?? {
      roles: [],
      label: destination({ ...settings, model, effort }),
    };
    entry.roles.push(role);
    groups.set(key, entry);
  }
  return (
    <section className="destinations" aria-label="Model destinations">
      <strong>Models this run can use</strong>
      {[...groups].map(([id, g]) => (
        <div key={id}>
          <small>{g.roles.join(" · ")}</small>
          <span>{g.label}</span>
        </div>
      ))}
      {settings.secondary && mode !== "Solo" && (
        <div>
          <small>Second reviewer</small>
          <span>{destination(settings.secondary)}</span>
        </div>
      )}
      {[
        settings.provider,
        mode !== "Solo" && settings.secondary?.provider,
      ].some(
        (provider) =>
          provider &&
          ["chatgpt", "claude_cli", "ollama", "lmstudio"].includes(provider),
      ) && (
        <small>
          Automatic CLI selection follows installed updates. Pin a version in
          Settings to keep it fixed.
        </small>
      )}
    </section>
  );
}
