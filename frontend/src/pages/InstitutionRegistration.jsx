import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiFetch } from "../api/client";
import { BrandLogo, usePageTitle } from "../branding/Brand";
import "../styles/dashboard.css";
import "../styles/onboarding.css";

const MAX_LOGO_SOURCE_BYTES = 5 * 1024 * 1024;
const MAX_STORED_LOGO_LENGTH = 1950;
const LOGO_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);
const UNIVERSITY_STEPS = ["Institution details", "Feature preferences", "Administrator profile", "Verify domain ownership"];
const DRAFT_KEY = "ekeekrta-institution-registration";
const RECEIPT_KEY = "ekeekrta-institution-receipt";
const EMPTY_FORM = { institution_type: "", name: "", email: "", logo_url: "", address: "", adminName: "", adminEmail: "", password: "", confirm: "" };
const STATUS_MESSAGES = {
  pending: ["Awaiting review", "The EKEEKRTA team will review your application before your administrator can sign in."],
  active: ["Approved", "Sign in with the administrator account you created to open your institution’s setup guide."],
  rejected: ["Application declined", "Contact the EKEEKRTA team for help with your application."],
  suspended: ["Access suspended", "Contact the EKEEKRTA team to ask about restoring access."],
};

function readSession(key) {
  try { return JSON.parse(sessionStorage.getItem(key)); }
  catch { return null; }
}

function saveSession(key, value) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(value));
  } catch { /* The form stays usable when browser storage is disabled. */ }
}

function ApplicationStatus({ application, onChecked }) {
  const [receipt, setReceipt] = useState(application?.receipt || "");
  const [result, setResult] = useState(application?.institution_name ? application : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copyNote, setCopyNote] = useState("");
  async function checkStatus(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const status = await apiFetch("/institutions/application-status", {
        method: "POST", body: JSON.stringify({ receipt: receipt.trim() }),
      });
      setResult(status);
      const updated = { receipt: receipt.trim(), ...status };
      saveSession(RECEIPT_KEY, updated);
      onChecked(updated);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  async function copyReceipt() {
    try {
      await navigator.clipboard.writeText(receipt.trim());
      setCopyNote("Receipt copied.");
    } catch { setCopyNote("Select the receipt and copy it manually."); }
  }
  const status = result && STATUS_MESSAGES[result.status];
  return <div className="application-status">
    <p>Use the receipt from your registration to check whether your institution has been approved.</p>
    {status && <section className="onboarding-status-card" aria-live="polite">
      <span className={`pill ${result.status === "active" ? "pill-ok" : "pill-muted"}`}>{status[0]}</span>
      <h2>{result.institution_name}</h2><p>{status[1]}</p>
      {result.status === "active" && <Link className="btn btn-primary" to="/login" state={{ from: "/admin/onboarding" }}>Sign in to set up your institution</Link>}
    </section>}
    <form onSubmit={checkStatus} className="application-receipt-form">
      {application?.receipt ? <details><summary>View or replace your application receipt</summary>
        <label className="field-label">Application receipt<textarea className="field" rows={3} value={receipt} maxLength={2048} onChange={event => { setReceipt(event.target.value); setResult(null); setCopyNote(""); }} /></label>
        <button className="btn btn-soft" type="button" onClick={copyReceipt}>Copy receipt</button>
        <p className="footnote">Keep it private. It expires 30 days after submission and can be used in another browser.</p>
      </details> : <label className="field-label">Application receipt<textarea className="field" rows={3} value={receipt} maxLength={2048} onChange={event => { setReceipt(event.target.value); setResult(null); setCopyNote(""); }} required /></label>}
      {copyNote && <p role="status" className="footnote">{copyNote}</p>}
      {error && <p role="alert" className="error-banner">{error}</p>}
      <div className="onboarding-actions"><button className="btn btn-primary" disabled={busy || !receipt.trim()}>{busy ? "Checking…" : "Check application status"}</button>
        <Link to="/register-institution">Register an institution</Link></div>
    </form>
  </div>;
}
const SETUP_PROFILES = {
  university: [
    { name: "Start with coursework", description: "Set up academic courses, staff and student accounts, and coursework.",
      features: ["bulk_accounts", "coursework", "assignments", "quizzes", "study_materials"] },
    { name: "Run online classes", description: "Add classroom scheduling, attendance, and teaching support.",
      features: ["coursework", "virtual_classroom", "calendar", "progress_insights", "ai_assistant"] },
    { name: "Connect an existing ERP", description: "Request user import, attendance synchronization, and academic exports.",
      features: ["bulk_accounts", "virtual_classroom", "erp_integration", "data_exchange"] },
  ],
  training_institution: [
    { name: "Run instructor-led training", description: "Set up batches, online classes, attendance, and learner progress.",
      features: ["bulk_accounts", "coursework", "virtual_classroom", "calendar", "progress_insights"] },
    { name: "Deliver self-paced training", description: "Provide study materials, replay classes, and issue completion certificates.",
      features: ["coursework", "study_materials", "assignments", "batch_recordings", "batch_certificates"] },
    { name: "Teach programming", description: "Request coding exercises, quizzes, and teaching support.",
      features: ["coursework", "programming_assessments", "quizzes", "progress_insights", "ai_assistant"] },
  ],
};

function loadLogoImage(file) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    const objectUrl = URL.createObjectURL(file);
    image.onload = () => { URL.revokeObjectURL(objectUrl); resolve(image); };
    image.onerror = () => { URL.revokeObjectURL(objectUrl); reject(new Error("The selected logo could not be read.")); };
    image.src = objectUrl;
  });
}

export async function prepareInstitutionLogo(file) {
  if (!file || !LOGO_TYPES.has(file.type)) throw new Error("Choose a PNG, JPEG, or WebP image.");
  if (file.size > MAX_LOGO_SOURCE_BYTES) throw new Error("Choose a logo smaller than 5 MB.");
  const image = await loadLogoImage(file);
  for (const size of [160, 128, 96, 80, 64]) {
    const scale = Math.min(1, size / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    for (const quality of [.82, .68, .52]) {
      const webp = canvas.toDataURL("image/webp", quality);
      if (webp.startsWith("data:image/webp") && webp.length <= MAX_STORED_LOGO_LENGTH) return webp;
      const jpeg = canvas.toDataURL("image/jpeg", quality);
      if (jpeg.length <= MAX_STORED_LOGO_LENGTH) return jpeg;
    }
  }
  throw new Error("This logo is too detailed to optimize. Choose a simpler image or use a hosted HTTPS image link.");
}

export default function InstitutionRegistration() {
  const [query, setQuery] = useSearchParams();
  const checkingStatus = query.get("view") === "status";
  usePageTitle(checkingStatus ? "Institution application status" : "Register your institution");
  const [draft] = useState(() => readSession(DRAFT_KEY));
  const [form, setForm] = useState(() => ({ ...EMPTY_FORM, ...draft?.profile, password: "", confirm: "" }));
  const requiresDns = form.institution_type !== "training_institution";
  const steps = requiresDns ? UNIVERSITY_STEPS : UNIVERSITY_STEPS.slice(0, 3);
  const [step, setStep] = useState(() => Math.min(2, Math.max(0, Number(draft?.step) || 0)));
  const heading = useRef(null);
  const focusNext = useRef(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [logoBusy, setLogoBusy] = useState(false);
  const [application, setApplication] = useState(() => readSession(RECEIPT_KEY));
  const [ownership, setOwnership] = useState(() => draft?.ownership?.expiresAt > Date.now() ? draft.ownership : null);
  const [challengeBusy, setChallengeBusy] = useState(false);
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState(false);
  const [featuresLoading, setFeaturesLoading] = useState(true);
  const [requested, setRequested] = useState(() => draft?.requested || []);
  const [setupProfile, setSetupProfile] = useState("");
  const [setupStatus, setSetupStatus] = useState("");
  const loadFeatures = useCallback(async () => {
    setFeaturesLoading(true);
    setCatalogError(false);
    try { setCatalog(await apiFetch("/institutions/registration-features")); }
    catch { setCatalogError(true); }
    finally { setFeaturesLoading(false); }
  }, []);
  useEffect(() => { loadFeatures(); }, [loadFeatures]);
  useEffect(() => {
    if (checkingStatus || (!form.institution_type && !form.name && !form.email)) return;
    const { institution_type, name, email, logo_url, address, adminName, adminEmail } = form;
    saveSession(DRAFT_KEY, { profile: { institution_type, name, email, logo_url, address, adminName, adminEmail }, step, requested, ownership });
  }, [checkingStatus, form, step, requested, ownership]);
  useEffect(() => {
    if (focusNext.current) heading.current?.focus();
    focusNext.current = false;
  }, [step, checkingStatus]);
  const options = catalog?.[form.institution_type] || [];
  const otherType = form.institution_type === "university" ? "training_institution" : "university";
  const otherFeatureIds = new Set((catalog?.[otherType] || []).map(option => option.id));
  const commonOptions = options.filter(option => otherFeatureIds.has(option.id));
  const typeOptions = options.filter(option => !otherFeatureIds.has(option.id));
  const allCommonSelected = commonOptions.every(option => requested.includes(option.id));
  const setupProfiles = SETUP_PROFILES[form.institution_type] || [];
  const selectedProfile = setupProfiles.find(profile => profile.name === setupProfile);
  const recommended = selectedProfile ? options.filter(option => selectedProfile.features.includes(option.id)) : [];
  const addRecommended = () => {
    setRequested(current => [...new Set([...current, ...recommended.map(option => option.id)])]);
    setSetupStatus("Recommended features are selected. Review or edit your choices below.");
  };
  const toggleAllCommon = () => {
    const commonIds = new Set(commonOptions.map(option => option.id));
    setRequested(current => allCommonSelected
      ? current.filter(id => !commonIds.has(id))
      : [...new Set([...current, ...commonIds])]);
  };
  const renderFeatureOptions = (items) => <div className="institution-type-options">
    {items.map(option => <label key={option.id} className={`institution-type-card institution-feature-card ${requested.includes(option.id) ? "selected" : ""}`}>
      <input type="checkbox" checked={requested.includes(option.id)}
        onChange={event => {
          const { checked } = event.currentTarget;
          setRequested(current => checked ? [...current, option.id] : current.filter(id => id !== option.id));
        }} />
      <span><strong>{option.label}</strong><small>{option.description}</small></span>
    </label>)}
  </div>;
  const update = ({ target: { name, value } }) => {
    if (name === "email" || name === "adminEmail") setOwnership(null);
    if (name === "institution_type") {
      const validFeatures = new Set((catalog?.[value] || []).map(option => option.id));
      setRequested(current => current.filter(id => validFeatures.has(id)));
      setSetupProfile("");
      setSetupStatus("");
    }
    setForm((current) => ({ ...current, [name]: value }));
  };
  const uploadLogo = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setError(""); setLogoBusy(true);
    try {
      const logoUrl = await prepareInstitutionLogo(file);
      setForm((current) => ({ ...current, logo_url: logoUrl }));
    }
    catch (err) { setError(err.message); }
    finally { setLogoBusy(false); event.target.value = ""; }
  };
  const requestChallenge = async () => {
    setError("");
    if (!form.email.trim() || !form.adminEmail.trim()) {
      setError("Enter your institution and administrator emails first.");
      return;
    }
    setChallengeBusy(true);
    try {
      const challenge = await apiFetch("/institutions/registration-challenge", {
        method: "POST",
        body: JSON.stringify({ institution_email: form.email.trim(), administrator_email: form.adminEmail.trim() }),
      });
      setOwnership({ ...challenge, expiresAt: Date.now() + challenge.expires_in_hours * 3600000 });
    } catch (err) { setError(err.message); }
    finally { setChallengeBusy(false); }
  };

  const changeStep = (next) => {
    setError("");
    focusNext.current = true;
    setStep(next);
  };
  const submit = async (event) => {
    event.preventDefault();
    setError("");
    if (step === 0) {
      if (form.name.trim().length < 2) return setError("Enter an institution name with at least two characters.");
      if (form.logo_url && !/^(https:\/\/|data:image\/)/i.test(form.logo_url)) return setError("Use an HTTPS link for your logo.");
    }
    if (step === 2) {
      if (form.adminName.trim().length < 2) return setError("Enter an administrator name with at least two characters.");
      if (form.email.trim().split("@").at(-1).toLowerCase() !== form.adminEmail.trim().split("@").at(-1).toLowerCase()) {
        return setError("The administrator email must use your institution’s email domain.");
      }
      if (new TextEncoder().encode(form.password).length > 72) return setError("Choose a password within 72 UTF-8 bytes.");
      if (form.password !== form.confirm) return setError("Passwords do not match.");
    }
    if (step < steps.length - 1) return changeStep(step + 1);
    if (form.password !== form.confirm) return setError("Passwords do not match.");
    if (requiresDns && !ownership) return setError("Get your DNS verification record before submitting.");
    if (requiresDns && ownership.expiresAt <= Date.now()) return setError("Your DNS verification record has expired. Generate a new record.");
    setBusy(true);
    try {
      const account = await apiFetch("/institutions/register", { method: "POST", body: JSON.stringify({
        institution: { institution_type: form.institution_type, name: form.name, email: form.email, logo_url: form.logo_url || null, address: form.address || null },
        administrator: { name: form.adminName, email: form.adminEmail, password: form.password },
        ...(requiresDns ? { ownership_challenge: ownership.challenge } : {}),
        ...(catalog ? { requested_features: requested } : {}),
      }) });
      const result = { receipt: account.application_receipt, institution_name: account.institution.name, status: account.institution.status };
      saveSession(RECEIPT_KEY, result);
      saveSession(DRAFT_KEY, null);
      setApplication(result);
      setForm(EMPTY_FORM);
      setOwnership(null);
      setRequested([]);
      setStep(0);
      focusNext.current = true;
      setQuery({ view: "status" }, { replace: true });
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  return <main className="onboarding-page">
    <header className="brand-onboarding-header"><Link className="platform-home" to="/login"><BrandLogo /></Link><Link to="/login">← Back to sign in</Link></header>
    <section className="card panel-card registration-panel">
      <p className="section-eyebrow">Institution onboarding</p><h1 ref={checkingStatus ? heading : null} tabIndex={-1}>{checkingStatus ? "Application status" : "Register your institution"}</h1>
      {checkingStatus ? <ApplicationStatus application={application} onChecked={setApplication} /> : <>
        <div className="onboarding-intro"><p>Create your institution profile and its first administrator account.</p>
          <Link to="/register-institution?view=status">Check an existing application</Link></div>
        <ol className="registration-steps" aria-label="Registration steps">{steps.map((label, index) =>
          <li key={label} aria-current={index === step ? "step" : undefined} className={index < step ? "complete" : ""}><span>{index < step ? "✓" : index + 1}</span>{label}</li>)}</ol>
        <form className="form-grid" onSubmit={submit}>
          <h2 className="wide" ref={heading} tabIndex={-1}>{steps[step]}</h2>
          {step === 0 && <>
          <fieldset className="wide institution-type-fieldset">
            <legend>Institution type</legend>
            <div className="institution-type-options">
              <label className={`institution-type-card ${form.institution_type === "university" ? "selected" : ""}`}>
                <input type="radio" name="institution_type" value="university" checked={form.institution_type === "university"} onChange={update} required disabled={busy} />
                <span><strong>University</strong><small>Academic departments, cohorts, semester progression, and optional ERP integration.</small></span>
              </label>
              <label className={`institution-type-card ${form.institution_type === "training_institution" ? "selected" : ""}`}>
                <input type="radio" name="institution_type" value="training_institution" checked={form.institution_type === "training_institution"} onChange={update} required disabled={busy} />
                <span><strong>Training institution</strong><small>Training programs, batches, trainer and learner accounts, and certificates.</small></span>
              </label>
            </div>
          </fieldset>
          <label className="field-label">Institution name<input className="field" name="name" value={form.name} onChange={update} minLength={2} maxLength={160} required /></label>
          <label className="field-label">Official institution email<input className="field" type="email" name="email" value={form.email} onChange={update} required /><small>Use the domain your institution controls. Staff and learner accounts use this domain.</small></label>
          <div className="field-label institution-logo-upload"><span>Institution logo</span><label className="logo-file-button"><input type="file" accept="image/png,image/jpeg,image/webp" onChange={uploadLogo} disabled={logoBusy} /><span>{logoBusy ? "Optimizing logo…" : "Choose logo image"}</span></label><small>PNG, JPEG, or WebP up to 5 MB. Optional.</small></div>
          <label className="field-label">Or use a hosted HTTPS logo URL<input className="field" type="url" name="logo_url" value={form.logo_url.startsWith("data:image/") ? "" : form.logo_url} onChange={update} maxLength={2048} placeholder="https://…" /></label>
          {form.logo_url && <div className="institution-logo-selection"><img className="institution-logo-preview" src={form.logo_url} alt="Institution logo preview" referrerPolicy="no-referrer" /><button className="btn btn-soft" type="button" onClick={() => setForm((current) => ({ ...current, logo_url: "" }))} disabled={logoBusy}>Remove logo</button></div>}
          <label className="field-label">Address <small>Optional</small><input className="field" name="address" value={form.address} onChange={update} maxLength={500} /></label>
          </>}
          {step === 1 && <fieldset className="wide institution-type-fieldset">
            <legend>Features you’d like to use</legend>
            <p className="footnote institution-feature-hint">Select any features you want help setting up. Your choices are shared with the EKEEKRTA team for review.</p>
            {featuresLoading && <p role="status">Loading feature options…</p>}
            {catalogError && <p className="footnote">Feature options couldn’t be loaded. <button className="btn-text" type="button" onClick={loadFeatures}>Try again</button></p>}
            {!!options.length && <div className="institution-feature-group">
              <h3>Setup assistant</h3>
              <label className="field-label">What would you like to set up first?
                <select className="field" value={setupProfile}
                  onChange={event => { setSetupProfile(event.target.value); setSetupStatus(""); }}>
                  <option value="">Choose an institution goal</option>
                  {setupProfiles.map(profile => <option key={profile.name}>{profile.name}</option>)}
                </select>
              </label>
              {selectedProfile && <div className="institution-setup-preview">
                <p>{selectedProfile.description}</p>
                <ul>{recommended.map(option => <li key={option.id}>{option.label}</li>)}</ul>
                <button className="btn btn-soft" type="button" onClick={addRecommended} disabled={!recommended.length}>Add recommended features</button>
              </div>}
              {setupStatus && <p className="footnote" role="status">{setupStatus}</p>}
            </div>}
            {commonOptions.length > 0 && <div className="institution-feature-group">
              <div className="split-row">
                <h3>Common features</h3>
                <button className="btn-text" type="button" onClick={toggleAllCommon}>
                  {allCommonSelected ? "Clear common features" : "Select all common features"}
                </button>
              </div>
              {renderFeatureOptions(commonOptions)}
            </div>}
            {typeOptions.length > 0 && <div className="institution-feature-group">
              <h3>{form.institution_type === "university" ? "University options" : "Training institution options"}</h3>
              {renderFeatureOptions(typeOptions)}
            </div>}
          </fieldset>}
          {step === 2 && <>
          <label className="field-label">Administrator name<input className="field" name="adminName" value={form.adminName} onChange={update} minLength={2} maxLength={120} required autoComplete="name" /></label>
          <label className="field-label">Administrator email<input className="field" type="email" name="adminEmail" value={form.adminEmail} onChange={update} disabled={challengeBusy || busy} required autoComplete="email" /><small>Must use the same institution domain.</small></label>
          <label className="field-label">Password<input className="field" type="password" name="password" value={form.password} onChange={update} minLength={12} maxLength={72} required autoComplete="new-password" /></label>
          <label className="field-label">Confirm password<input className="field" type="password" name="confirm" value={form.confirm} onChange={update} minLength={12} maxLength={72} required autoComplete="new-password" /></label>
          <p className="footnote wide">Use at least 12 characters. If you reload this tab, re-enter your password to continue.</p>
          </>}
          {step === 3 && <div className="field-label wide onboarding-domain">
            <dl className="onboarding-application-summary">
              <div><dt>Institution</dt><dd>{form.name}</dd></div><div><dt>Administrator</dt><dd>{form.adminEmail}</dd></div>
              <div><dt>Features requested</dt><dd>{catalog ? requested.length : "Preferences unavailable"}</dd></div>
            </dl>
            <p>Generate a TXT record and ask your institution’s IT team to add it to your domain’s DNS. When it’s visible, submit your application for operator review.</p>
            <div><button className="btn btn-soft" type="button" onClick={requestChallenge} disabled={busy || challengeBusy}>{challengeBusy ? "Preparing record…" : ownership ? "Generate a new record" : "Get DNS verification record"}</button></div>
            {ownership && <div className="institution-dns-record" role="status">
              <dl>
                <dt>Type</dt><dd>TXT</dd>
                <dt>Full record name</dt><dd><code>{ownership.record_name}</code></dd>
                <dt>Value</dt><dd><code>{ownership.record_value}</code></dd>
              </dl>
              <small>If your DNS provider appends the domain automatically, enter only <code>{ownership.record_name.split(".")[0]}</code> as the record name. This record can be used for verification until {new Date(ownership.expiresAt).toLocaleString()}.</small>
            </div>}
            <p className="footnote">If you applied before DNS verification was introduced, use the original contact email, administrator email, and password.</p>
          </div>}
          {error && <p className="error-banner wide" role="alert">{error}</p>}
          <div className="wide onboarding-actions">
            {step > 0 && <button type="button" className="btn btn-soft" disabled={busy || challengeBusy} onClick={() => changeStep(step - 1)}>Back</button>}
            <button className="btn btn-primary" disabled={busy || logoBusy || challengeBusy || (step === 3 && !ownership)}>{busy ? "Submitting…" : step === 3 ? "Verify DNS and submit for review" : step === steps.length - 1 ? "Submit for review" : "Continue"}</button>
          </div>
        </form>
      </>}
    </section>
  </main>;
}
