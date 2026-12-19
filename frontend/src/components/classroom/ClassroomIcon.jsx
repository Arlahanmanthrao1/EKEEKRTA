const shapes = {
  mic: <><rect x="9" y="2.75" width="6" height="11.5" rx="3" /><path d="M5.75 10.75v.5a6.25 6.25 0 0 0 12.5 0v-.5M12 17.5v3.75m-3 0h6" /></>,
  "mic-off": <><path d="M9 10v1.25a3 3 0 0 0 5.25 2M9.4 4.25a3 3 0 0 1 5.6 1.5v4M5.75 10.75v.5a6.25 6.25 0 0 0 10.6 4.48m1.9-4.98v.5a6.3 6.3 0 0 1-.13 1.25M12 17.5v3.75m-3 0h6M3 3l18 18" /></>,
  video: <><rect x="3" y="6" width="13" height="12" rx="2.1" /><path d="m16 10 4.2-2.45a.55.55 0 0 1 .8.5v7.9a.55.55 0 0 1-.8.5L16 14" /></>,
  "video-off": <path d="M3 8.5V16a2 2 0 0 0 2 2h9a2 2 0 0 0 1.4-.58M7.5 6H14a2 2 0 0 1 2 2v2l4.2-2.45a.55.55 0 0 1 .8.5v7.9M3 3l18 18" />,
  screen: <><rect x="3" y="4" width="18" height="13" rx="2" /><path d="M8 21h8m-4-4v4m-3-10 3-3 3 3m-3-3v6" /></>,
  hand: <path d="M7 12V7a1.3 1.3 0 0 1 2.6 0v4-6a1.3 1.3 0 0 1 2.6 0v6-7a1.3 1.3 0 1 1 2.6 0v7-4a1.3 1.3 0 0 1 2.6 0v6l1.2-1.25a1.5 1.5 0 0 1 2.2 2l-3.4 4.5a6 6 0 0 1-9.8-.15L4.4 14.5a1.4 1.4 0 0 1 2-1.95l1.1 1" />,
  chat: <path d="M20.5 11.5a7.5 7.5 0 0 1-7.5 7.5H5l1.6-3a7.5 7.5 0 0 1-1.1-4.5 7.5 7.5 0 0 1 15 0ZM9.5 11.5h7" />,
  users: <><circle cx="9" cy="8" r="3" /><path d="M3 19v-1.25A3.75 3.75 0 0 1 6.75 14h4.5A3.75 3.75 0 0 1 15 17.75V19m1-14a3 3 0 0 1 0 6m1.5 3.15A3.5 3.5 0 0 1 21 17.65V19" /></>,
  grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.3" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.3" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.3" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.3" /></>,
  focus: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M16.25 4v16M18.5 9.5h.25m-.25 5h.25" /><circle cx="9.7" cy="10" r="2" /><path d="M6.4 16a3.5 3.5 0 0 1 6.6 0" /></>,
  fullscreen: <path d="M3.75 9V5.75a2 2 0 0 1 2-2H9m6 0h3.25a2 2 0 0 1 2 2V9m0 6v3.25a2 2 0 0 1-2 2H15m-6 0H5.75a2 2 0 0 1-2-2V15" />,
  window: <path d="M9 3.75V7a2 2 0 0 1-2 2H3.75m16.5 0H17a2 2 0 0 1-2-2V3.75m-11.25 11.25H7a2 2 0 0 1 2 2v3.25m6 0V17a2 2 0 0 1 2-2h3.25" />,
  leave: <path d="M3.1 12.65a13.7 13.7 0 0 1 17.8 0c.7.6.85 1.6.55 2.45l-.6 1.4a1.2 1.2 0 0 1-1.45.66l-3.1-.96a1.2 1.2 0 0 1-.83-1.28l.15-1.28a8.8 8.8 0 0 0-7.24 0l.15 1.28a1.2 1.2 0 0 1-.83 1.28l-3.1.96a1.2 1.2 0 0 1-1.45-.66l-.6-1.4c-.3-.85-.15-1.85.55-2.45Z" />,
  back: <path d="M20 12H4m0 0 6-6m-6 6 6 6" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  search: <><circle cx="10.75" cy="10.75" r="5.75" /><path d="m15 15 4 4" /></>,
  check: <><circle cx="12" cy="12" r="8.5" /><path d="m8.5 12 2.25 2.25 4.75-4.75" /></>,
  alert: <><circle cx="12" cy="12" r="8.5" /><path d="M12 8v4.5m0 3.25h.01" /></>,
  clock: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
  settings: <><path d="M4 7h7m4 0h5M4 17h3m4 0h9" /><circle cx="13" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></>,
};

export default function ClassroomIcon({ name, size = 20 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {shapes[name]}
    </svg>
  );
}
