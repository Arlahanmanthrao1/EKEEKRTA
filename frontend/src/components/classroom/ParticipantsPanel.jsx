import { useEffect, useRef, useState } from "react";
import Icon from "./ClassroomIcon";

export function participantInitials(name) {
  return name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();
}

export default function ParticipantsPanel({ participants, raisedHands, localId, onClose, onModerate }) {
  const [query, setQuery] = useState("");
  const closeRef = useRef(null);
  useEffect(() => { closeRef.current?.focus({ preventScroll: true }); }, []);

  const hands = participants.filter(({ id }) => raisedHands[id]).length;
  const visible = participants
    .filter(({ displayName }) => displayName.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => {
      const firstRaised = raisedHands[a.id];
      const secondRaised = raisedHands[b.id];
      if (firstRaised && secondRaised) return firstRaised - secondRaised;
      if (firstRaised || secondRaised) return firstRaised ? -1 : 1;
      if (a.id === localId || b.id === localId) return a.id === localId ? -1 : 1;
      return a.displayName.localeCompare(b.displayName);
    });

  return (
    <aside id="classroom-people" className="classroom-people" aria-labelledby="classroom-people-title"
      onKeyDown={event => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}>
      <div className="classroom-people-heading">
        <div>
          <h2 id="classroom-people-title">People</h2>
          <p>{participants.length} in the meeting{hands > 0 && ` · ${hands} ${hands === 1 ? "hand" : "hands"} raised`}</p>
        </div>
        <button ref={closeRef} className="classroom-icon-button" type="button" onClick={onClose} aria-label="Close people panel">
          <Icon name="close" size={19} />
        </button>
      </div>
      <label className="classroom-people-search">
        <Icon name="search" size={17} />
        <input type="search" value={query} onChange={event => setQuery(event.target.value)}
          placeholder="Find a participant" aria-label="Find a participant" />
      </label>
      {visible.length ? (
        <ul className="classroom-people-list">
          {visible.map(({ id, displayName }) => (
            <li key={id}>
              <span className="classroom-person-avatar" aria-hidden="true">{participantInitials(displayName)}</span>
              <span className="classroom-person-name">{displayName}{id === localId && <small> (you)</small>}</span>
              {raisedHands[id] > 0 && <span className="classroom-raised-hand"><Icon name="hand" size={16} /> Hand raised</span>}
            </li>
          ))}
        </ul>
      ) : <p className="classroom-people-empty">{query.trim() ? "No matching participants." : "Waiting for participants…"}</p>}
      {onModerate && <div className="classroom-people-footer">
        <button type="button" className="classroom-control" onClick={onModerate}>
          <Icon name="settings" size={16} /> Participant moderation
        </button>
      </div>}
    </aside>
  );
}
