const meetingPlatforms = [
  { id: "ekeekrta", name: "Ekeekrta Meet", mark: "E", state: "Built-in", text: "Start or schedule a class from a course or training batch. Learners join the classroom here." },
  { id: "zoom", name: "Zoom", mark: "Z", state: "Setup required", text: "Embedded classes require an authorized Zoom Meeting SDK app. Existing shared Zoom links open in Zoom." },
  { id: "google", name: "Google Meet", mark: "G", state: "External only", text: "Shared Google Meet links open in Google Meet. Use Ekeekrta Meet for classes that must stay in this workspace." },
];

export default function MeetingPlatforms() {
  return <section className="card panel-card meeting-platforms" aria-labelledby="meeting-platforms-heading">
    <h2 id="meeting-platforms-heading">Meeting platforms</h2>
    <ul>{meetingPlatforms.map(({ id, name, mark, state, text }) => <li key={id}>
      <span className="meeting-platform-icon" data-platform={id} aria-hidden="true">{mark}</span>
      <div><h3>{name}</h3><p>{text}</p></div>
      <span className="pill pill-muted">{state}</span>
    </li>)}</ul>
  </section>;
}
