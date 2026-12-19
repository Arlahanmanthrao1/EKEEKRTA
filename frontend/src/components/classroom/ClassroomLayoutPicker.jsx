import { useRef } from "react";
import Icon from "./ClassroomIcon";

const layouts = [
  { id: "auto", label: "Auto", icon: "settings", detail: "Gallery for small groups, speaker for larger classes. Shared screens take priority." },
  { id: "speaker", label: "Speaker", icon: "focus", detail: "Give the speaker or shared screen the most space." },
  { id: "gallery", label: "Gallery", icon: "grid", detail: "Show participants in an even grid." },
];

export default function ClassroomLayoutPicker({ value, tileView, disabled, onChange }) {
  const dialogRef = useRef(null);
  const mode = tileView ? "Gallery" : "Speaker";

  return (
    <>
      <button className="classroom-tool classroom-layout-trigger" type="button" disabled={disabled}
        aria-haspopup="dialog" aria-label={`Change layout, ${mode} view`} onClick={() => dialogRef.current?.showModal()}>
        <span className="classroom-tool-icon"><Icon name={tileView ? "grid" : "focus"} /></span>
        <span>Layout</span>
      </button>
      <dialog ref={dialogRef} className="classroom-confirm classroom-layout-picker" aria-labelledby="classroom-layout-title">
        <div className="classroom-picker-heading">
          <div>
            <h2 id="classroom-layout-title">Video layout</h2>
            <p>Choose how this class appears on your screen.</p>
          </div>
          <form method="dialog">
            <button type="submit" className="classroom-icon-button" aria-label="Close layout settings">
              <Icon name="close" size={18} />
            </button>
          </form>
        </div>
        <fieldset className="classroom-layout-options">
          <legend className="classroom-visually-hidden">Video layout</legend>
          {layouts.map(({ id, label, icon, detail }) => (
            <label key={id} className="classroom-layout-option">
              <Icon name={icon} size={20} />
              <span><strong>{label}</strong><small>{detail}</small></span>
              <input type="radio" name="classroom-layout-choice" value={id} checked={value === id}
                onChange={() => onChange(id)} autoFocus={value === id} />
            </label>
          ))}
        </fieldset>
        <form method="dialog" className="classroom-picker-actions">
          <button type="submit" className="classroom-picker-done">Done</button>
        </form>
      </dialog>
    </>
  );
}
