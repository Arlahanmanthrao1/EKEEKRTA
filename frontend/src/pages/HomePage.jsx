import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { BrandMark } from "../branding/Brand";
import "../styles/home.css";

const navigation = [["home", "Home"], ["about", "About"], ["features", "Features"], ["ai", "AI"], ["contact", "Contact"]];
const features = [
  ["Institution management", "Register and verify your institution, set up departments or training domains, and manage accounts and permissions."],
  ["Courses and batches", "Organize university courses by cohort or create training batches with assigned trainers, ordered lessons, and completion rules."],
  ["Learning activities", "Create assignments and quizzes, return grades, and share notes, study materials, and previous-year questions."],
  ["Virtual classrooms", "Schedule or start classes, share your screen, use chat and hand raising, and view class history."],
  ["Attendance and progress", "Review attendance from meeting activity. Training institutions can track batch progress and issue eligible learners certificates."],
  ["Institution integrations", "University administrators can review ERP directory imports and configure course and attendance synchronization."],
];
const principles = [
  ["One environment", "Connect teaching, coursework, attendance, and administration in one place."],
  ["Institution controlled", "Give each institution its own workspace, settings, and records."],
  ["Role-aware by design", "Give administrators, educators, and learners access to the work their roles require."],
];

export default function HomePage({ dashboard }) {
  const [navOpen, setNavOpen] = useState(false);
  const navToggle = useRef(null);
  useEffect(() => {
    document.title = "Ekeekrta LMS | Learning platform for universities and training institutions";
    const canonical = document.createElement("link");
    canonical.rel = "canonical";
    canonical.href = "https://ekeekrta.in/";
    document.head.append(canonical);
    return () => canonical.remove();
  }, []);

  const login = dashboard || "/login";
  const loginLabel = dashboard ? "Open Dashboard" : "Institution Login";
  return <div className="public-home" id="home">
    <a className="home-skip" href="#home-main">Skip to content</a>
    <header className="home-header">
      <div className="home-nav-wrap home-width" onKeyDown={event => {
        if (event.key === "Escape" && navOpen) {
          setNavOpen(false);
          navToggle.current?.focus();
        }
      }}>
        <a className="home-brand" href="#home" aria-label="Ekeekrta LMS home"><BrandMark size={38} /> EKEEKRTA</a>
        <button ref={navToggle} className="home-menu-toggle" type="button" onClick={() => setNavOpen(open => !open)}
          aria-controls="home-main-navigation" aria-expanded={navOpen}>
          <span aria-hidden="true">{navOpen ? "×" : "☰"}</span> Menu
        </button>
        <nav id="home-main-navigation" data-open={navOpen} aria-label="Main navigation">
          {navigation.map(([id, label]) => <a key={id} href={"#" + id} onClick={() => setNavOpen(false)}>{label}</a>)}
        </nav>
        <div className="home-auth">
          <Link className="home-button home-button-secondary" to={login}>{loginLabel}</Link>
          <Link className="home-button home-button-primary" to="/register-institution">Register Your Institution</Link>
        </div>
      </div>
    </header>
    <main id="home-main">
      <div className="home-hero-bg">
        <section className="home-hero home-width" aria-labelledby="home-title">
          <div>
            <p className="home-kicker home-tag">Designed for educational institutions</p>
            <h1 id="home-title">One connected platform for the <span>entire institution.</span></h1>
            <p className="home-lead">EKEEKRTA brings learning management, virtual classrooms, attendance, institutional information, and academic support into one connected environment.</p>
            <div className="home-actions">
              <Link className="home-button home-button-primary" to="/register-institution">Register Your Institution <span aria-hidden="true">→</span></Link>
              <Link className="home-button home-button-secondary" to={login}>{loginLabel}</Link>
            </div>
            <a className="home-explore" href="#features">Explore Features <span aria-hidden="true">›</span></a>
          </div>
          <div className="home-portal">
            <div className="home-portal-bar"><span aria-hidden="true"><i /><i /><i /></span>ekeekrta.in</div>
            <div className="home-portal-body">
              <BrandMark size={54} />
              <p className="home-kicker">Ekeekrta institution portal</p>
              <h2>Every institution.<br />One learning space.</h2>
              <p>Classes, coursework, and progress in a space your institution can call its own.</p>
              <Link className="home-button home-button-primary" to={login}>{dashboard ? loginLabel : "Open institution login"} <span aria-hidden="true">→</span></Link>
              <Link className="home-register-link" to="/register-institution">Register an institution <span aria-hidden="true">›</span></Link>
            </div>
          </div>
        </section>
      </div>
      <section id="about" className="home-section home-width home-two">
        <div><p className="home-kicker">About Ekeekrta</p><h2>Education works better when its systems work together.</h2>
          <p>Universities can manage departments, semester courses, and ERP reporting. Training institutions can organize programs, deliver courses in batches, and track progress through certification.</p></div>
        <ul className="home-principles">{principles.map(([heading, copy]) => <li key={heading}><h3>{heading}</h3><p>{copy}</p></li>)}</ul>
      </section>
      <div className="home-tint"><section id="features" className="home-section home-width">
        <p className="home-kicker">Platform features</p><h2>The essentials of institutional learning.</h2>
        <div className="home-feature-grid">{features.map(([heading, copy]) => <article key={heading}><h3>{heading}</h3><p>{copy}</p></article>)}</div>
      </section></div>
      <section id="ai" className="home-section home-width home-two">
        <div><p className="home-kicker">Ekeekrta AI</p><h2>Intelligence with institutional control.</h2>
          <p>Use AI to draft learning activities and help review learner progress. Educators review drafts before sharing them with learners.</p></div>
        <div className="home-info-card"><h3>AI-assisted workflows</h3><ul><li>Draft assignments and quizzes for faculty review.</li><li>Review lecture-note drafts from captured class captions.</li><li>Explore target-CGPA scenarios and student progress.</li></ul></div>
      </section>
      <div className="home-tint"><section id="contact" className="home-section home-width home-two">
        <div><p className="home-kicker">Contact</p><h2>Let’s talk about your institution.</h2><p>Verified contact details will be published here. You can begin institution setup through the registration portal.</p></div>
        <div className="home-actions"><Link className="home-button home-button-primary" to="/register-institution">Register Your Institution</Link><Link className="home-button home-button-secondary" to={login}>{loginLabel}</Link></div>
      </section></div>
    </main>
    <footer className="home-footer home-width"><a className="home-brand" href="#home"><BrandMark size={32} /> EKEEKRTA</a><nav aria-label="Footer navigation">{navigation.map(([id, label]) => <a key={id} href={"#" + id}>{label}</a>)}</nav></footer>
  </div>;
}
