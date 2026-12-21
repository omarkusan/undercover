import { useState } from "react";
import {
  api,
  type SettingName,
  type Settings,
  type SettingValues,
} from "./api";
import { type Appearance, saveAppearance, savedAppearance } from "./appearance";
import { ConfirmDialog } from "./ConfirmDialog";
import { dateTime, money, words } from "./format";
import { useHandler } from "./handler";
import { Loading, PageHeader, Problem } from "./Page";
import {
  changesBetween,
  entered,
  field,
  MEASURES,
  shown,
  stored,
  valid,
} from "./settingFields";
import { useData } from "./useData";

function Value({
  id,
  values,
  editing,
  onChange,
}: Readonly<{
  id: string;
  values: SettingValues;
  editing: boolean;
  onChange: (values: SettingValues) => void;
}>) {
  const found = field(id);
  const value = found.get(values);
  if (!editing) return <span className="mono">{shown(found.unit, value)}</span>;
  const percentage = ["share", "points", "fraction"].includes(found.unit);
  return (
    <span className="field">
      <span aria-hidden="true" className="unit">
        {found.unit === "dollars" ? "$" : ""}
      </span>
      <input
        id={found.id}
        aria-label={found.label}
        type="number"
        min={0}
        step={found.unit === "count" ? 1 : "any"}
        value={Number.isNaN(value) ? "" : entered(found.unit, value)}
        onChange={(event) => {
          onChange(
            found.set(values, stored(found.unit, event.target.valueAsNumber)),
          );
        }}
      />
      <span aria-hidden="true" className="unit">
        {percentage ? "%" : ""}
      </span>
    </span>
  );
}

function LastChange({
  settings,
  setting,
}: Readonly<{ settings: Settings; setting: SettingName }>) {
  const change = settings.changes[setting];
  if (!change) return <span className="muted">As set up</span>;
  return (
    <span className="muted">
      {change.changed_by}, {dateTime(change.changed_at)}
    </span>
  );
}

function Row({
  id,
  settings,
  values,
  editing,
  onChange,
}: Readonly<{
  id: string;
  settings: Settings;
  values: SettingValues;
  editing: boolean;
  onChange: (values: SettingValues) => void;
}>) {
  const found = field(id);
  return (
    <tr>
      <th scope="row">
        {editing ? (
          <label htmlFor={found.id}>{found.label}</label>
        ) : (
          found.label
        )}
      </th>
      <td className="number">
        <Value id={id} values={values} editing={editing} onChange={onChange} />
      </td>
      <td>
        <LastChange settings={settings} setting={found.setting} />
      </td>
    </tr>
  );
}

function SettingsTable({
  label,
  ids,
  ...row
}: Readonly<{
  label: string;
  ids: string[];
  settings: Settings;
  values: SettingValues;
  editing: boolean;
  onChange: (values: SettingValues) => void;
}>) {
  return (
    <table className="settings-table" aria-label={label}>
      <thead>
        <tr>
          <th scope="col">Setting</th>
          <th scope="col" className="number">
            Value
          </th>
          <th scope="col">Last changed</th>
        </tr>
      </thead>
      <tbody>
        {ids.map((id) => (
          <Row key={id} id={id} {...row} />
        ))}
      </tbody>
    </table>
  );
}

function AppearancePanel() {
  const [appearance, setAppearance] = useState(savedAppearance);
  const options: [Appearance, string][] = [
    ["light", "Light"],
    ["dark", "Dark"],
    ["system", "The same as this computer"],
  ];
  return (
    <section className="panel" aria-labelledby="appearance">
      <h2 id="appearance">Appearance</h2>
      <p className="muted panel-intro">
        This browser remembers your choice. It doesn't change the dashboard for
        anyone else.
      </p>
      <fieldset className="choices">
        <legend className="visually-hidden">Appearance</legend>
        {options.map(([value, label]) => (
          <label key={value} className="check">
            <input
              type="radio"
              name="appearance"
              value={value}
              checked={appearance === value}
              onChange={() => {
                setAppearance(value);
                saveAppearance(value);
              }}
            />
            {label}
          </label>
        ))}
      </fieldset>
    </section>
  );
}

function Actions({
  settings,
  draft,
  onDraft,
  onSave,
}: Readonly<{
  settings: Settings;
  draft: SettingValues | undefined;
  onDraft: (values: SettingValues | undefined) => void;
  onSave: () => void;
}>) {
  if (!draft) {
    return (
      <button
        type="button"
        className="primary"
        onClick={() => {
          onDraft(settings.values);
        }}
      >
        Change settings
      </button>
    );
  }
  const changed = changesBetween(settings.values, draft).length > 0;
  return (
    <>
      <button
        type="button"
        className="secondary"
        onClick={() => {
          onDraft(undefined);
        }}
      >
        Cancel
      </button>
      <button
        type="button"
        className="primary"
        disabled={!changed || !valid(draft)}
        onClick={onSave}
      >
        Save changes
      </button>
    </>
  );
}

function ModelsAllowed({ settings }: Readonly<{ settings: Settings }>) {
  return (
    <section className="panel" aria-labelledby="models">
      <h2 id="models">Models the claim agent may use</h2>
      <p className="muted panel-intro">
        Set in a file in our records, so they can't be changed here. Prices are
        in dollars per million tokens.
      </p>
      <div className="table-scroll">
        <table aria-label="Models the claim agent may use">
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Reasoning efforts</th>
              <th scope="col" className="number">
                Input
              </th>
              <th scope="col" className="number">
                Output
              </th>
            </tr>
          </thead>
          <tbody>
            {settings.models_allowed.map((model) => (
              <tr key={model.model}>
                <td>
                  {model.name}
                  <span className="cell-note mono">{model.model}</span>
                </td>
                <td>{model.reasoning_efforts.map(words).join(", ")}</td>
                <td className="number">
                  {money(model.price_per_million_tokens.input)}
                </td>
                <td className="number">
                  {money(model.price_per_million_tokens.output)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Sections(
  props: Readonly<{
    settings: Settings;
    values: SettingValues;
    editing: boolean;
    onChange: (values: SettingValues) => void;
  }>,
) {
  return (
    <>
      <section className="panel" aria-labelledby="payouts">
        <h2 id="payouts">Payouts</h2>
        <p className="muted panel-intro">
          An approval over the limit waits for a handler's sign-off. A new limit
          applies to the decisions recorded after it.
        </p>
        <SettingsTable label="Payouts" ids={["approval-limit"]} {...props} />
      </section>
      <section className="panel" aria-labelledby="objectives">
        <h2 id="objectives">Business objectives</h2>
        <p className="muted panel-intro">
          A new version is kept only if its held-out scores meet these floors.
        </p>
        <SettingsTable
          label="Business objectives"
          ids={["objective-accuracy", "objective-grade"]}
          {...props}
        />
      </section>
      <section className="panel" aria-labelledby="noise">
        <h2 id="noise">Noise and tolerance</h2>
        <p className="muted panel-intro">
          A new version is kept when at least one measure improves by more than
          its noise and none gets worse by more than its tolerance. Accuracy is
          compared as a difference in percentage points, the grade as a
          difference on the scale from 0 for F to 3 for A, and cost and time as
          a share of the old value.
        </p>
        <SettingsTable
          label="Noise and tolerance"
          ids={MEASURES.flatMap(([measure]) => [
            `noise-${measure}`,
            `tolerance-${measure}`,
          ])}
          {...props}
        />
      </section>
      <section className="panel" aria-labelledby="rounds">
        <h2 id="rounds">Rounds of improvement</h2>
        <p className="muted panel-intro">
          The spending limit covers the improver's own model calls, every
          evaluation in the round and the judge. A round works to the settings
          as they stood when it started.
        </p>
        <SettingsTable
          label="Rounds of improvement"
          ids={["spending-limit", "round-claim-agents"]}
          {...props}
        />
      </section>
      <ModelsAllowed settings={props.settings} />
    </>
  );
}

export function SettingsPage() {
  const handler = useHandler();
  const { data: settings, failed, setData } = useData(api.settings, false);
  const [draft, setDraft] = useState<SettingValues>();
  const [confirming, setConfirming] = useState(false);
  const canChange = handler?.can_approve_over_limit ?? false;

  return (
    <>
      <PageHeader
        title="Settings"
        intro="The settings the claim agent and the improver work to. The improver can't change any of them."
        actions={
          canChange &&
          settings && (
            <Actions
              settings={settings}
              draft={draft}
              onDraft={setDraft}
              onSave={() => {
                setConfirming(true);
              }}
            />
          )
        }
      />
      {!canChange && handler && (
        <p className="notice">
          You can see the settings, but only a handler who can sign off payouts
          over the limit can change them, and {handler.name} can't.
        </p>
      )}
      {failed && (
        <Problem>
          The settings can't be loaded right now. Reload the page to try again.
        </Problem>
      )}
      {!settings && !failed && <Loading>Loading the settings</Loading>}
      {settings && (
        <Sections
          settings={settings}
          values={draft ?? settings.values}
          editing={draft !== undefined}
          onChange={setDraft}
        />
      )}
      <AppearancePanel />
      {confirming && settings && draft && (
        <ConfirmDialog
          title="Change the settings?"
          confirmLabel="Change the settings"
          onConfirm={() =>
            api.changeSettings(draft).then((saved) => {
              setData(saved);
              setDraft(undefined);
            })
          }
          onClose={() => {
            setConfirming(false);
          }}
        >
          <p>These take effect at once, and record your name:</p>
          <ul>
            {changesBetween(settings.values, draft).map((change) => (
              <li key={change}>{change}</li>
            ))}
          </ul>
        </ConfirmDialog>
      )}
    </>
  );
}
