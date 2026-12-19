import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/client";
import { BrandLogo, usePageTitle } from "../branding/Brand";
import "../styles/dashboard.css";

const MAX_LOGO_SOURCE_BYTES = 5 * 1024 * 1024;
const MAX_STORED_LOGO_LENGTH = 1950;
const LOGO_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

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
  usePageTitle("Register your institution");
  const [form, setForm] = useState({ institution_type: "", name: "", email: "", logo_url: "", address: "", adminName: "", adminEmail: "", password: "", confirm: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [logoBusy, setLogoBusy] = useState(false);
  const [created, setCreated] = useState(null);
  const [ownership, setOwnership] = useState(null);
  const [challengeBusy, setChallengeBusy] = useState(false);
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState(false);
  const [featuresLoading, setFeaturesLoading] = useState(true);
  const [requested, setRequested] = useState([]);
  const loadFeatures = useCallback(async () => {
    setFeaturesLoading(true);
    setCatalogError(false);
    try { setCatalog(await apiFetch("/institutions/registration-features")); }
    catch { setCatalogError(true); }
    finally { setFeaturesLoading(false); }
  }, []);
  useEffect(() => { loadFeatures(); }, [loadFeatures]);
  const options = catalog?.[form.institution_type] || [];
  const otherType = form.institution_type === "university" ? "training_institution" : "university";
  const otherFeatureIds = new Set((catalog?.[otherType] || []).map(option => option.id));
  const commonOptions = options.filter(option => otherFeatureIds.has(option.id));
  const typeOptions = options.filter(option => !otherFeatureIds.has(option.id));
  const allCommonSelected = commonOptions.every(option => requested.includes(option.id));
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
      setOwnership(challenge);
    } catch (err) { setError(err.message); }
    finally { setChallengeBusy(false); }
  };

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    if (form.password !== form.confirm) return setError("Passwords do not match.");
    if (!ownership) return setError("Get your DNS verification record before submitting.");
    setBusy(true);
    try {
      const account = await apiFetch("/institutions/register", { method: "POST", body: JSON.stringify({
        institution: { institution_type: form.institution_type, name: form.name, email: form.email, logo_url: form.logo_url || null, address: form.address || null },
        administrator: { name: form.adminName, email: form.adminEmail, password: form.password },
        ownership_challenge: ownership.challenge,
        ...(catalog ? { requested_features: requested } : {}),
      }) });
      setCreated(account);
      setForm((current) => ({ ...current, password: "", confirm: "" }));
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  return <main className="onboarding-page">
    <header className="brand-onboarding-header"><Link className="platform-home" to="/login"><BrandLogo /></Link><Link to="/login">← Back to sign in</Link></header>
    <section className="card panel-card">
      <p className="section-eyebrow">Institution onboarding</p><h1>Register your institution</h1>
      {created ? <div role="status"><h2>{created.institution.name} was submitted for review</h2><p>The Ekeekrta team must approve this institution before {created.email} can sign in.</p>
        {Boolean(created.institution.requested_features?.length) && <p>Requested features: {options.filter(option => created.institution.requested_features.includes(option.id)).map(option => option.label).join(", ")}.</p>}
        <Link className="btn btn-primary" to="/login">Return to sign in</Link></div> : <>
        <p>Create an institution profile and its first administrator. Students and staff accounts are created by the administrator after setup.</p>
        <p className="footnote">Use your official institution email domain. Your institution’s IT administrator must add a DNS record before you can submit for review.</p>
        <p className="footnote">Already applied before DNS verification was added? Use the same contact email, administrator email, and password to verify the pending application.</p>
        <form className="form-grid" onSubmit={submit}>
          <h2 className="wide">1. Institution details</h2>
          <fieldset className="wide institution-type-fieldset">
            <legend>Institution type</legend>
            <div className="institution-type-options">
              <label className={`institution-type-card ${form.institution_type === "university" ? "selected" : ""}`}>
                <input type="radio" name="institution_type" value="university" checked={form.institution_type === "university"} onChange={update} required disabled={busy} />
                <span><strong>University</strong><small>Academic departments, cohorts, semester progression, and optional ERP integration.</small></span>
              </label>
              <label className={`institution-type-card ${form.institution_type === "training_institution" ? "selected" : ""}`}>
                <input type="radio" name="institution_type" value="training_institution" checked={form.institution_type === "training_institution"} onChange={update} required disabled={busy} />
                <span><strong>Training institution</strong><small>Courses, classes, assignments, quizzes, attendance, programming assessments, and AI—without ERP integration.</small></span>
              </label>
            </div>
          </fieldset>
          {form.institution_type && <fieldset className="wide institution-type-fieldset" disabled={busy}>
            <legend>Features you’d like to use</legend>
            <p className="footnote institution-feature-hint">Select any features you want help setting up. Your choices are shared with the EKEEKRTA team for review.</p>
            {featuresLoading && <p role="status">Loading feature options…</p>}
            {catalogError && <p className="footnote">Feature options couldn’t be loaded. <button className="btn-text" type="button" onClick={loadFeatures}>Try again</button></p>}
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
          <label className="field-label">Institution name<input className="field" name="name" value={form.name} onChange={update} minLength={2} maxLength={160} required /></label>
          <label className="field-label">Official institution email<input className="field" type="email" name="email" value={form.email} onChange={update} disabled={challengeBusy || busy} required /><small>This email’s domain will be required for staff and student accounts.</small></label>
          <div className="field-label institution-logo-upload"><span>Institution logo</span><label className="logo-file-button"><input type="file" accept="image/png,image/jpeg,image/webp" onChange={uploadLogo} disabled={busy || logoBusy} /><span>{logoBusy ? "Optimizing logo…" : "Choose logo image"}</span></label><small>PNG, JPEG, or WebP up to 5 MB. The image is optimized for the portal and saved with the institution profile.</small></div>
          <label className="field-label">Or use a hosted HTTPS logo URL<input className="field" type="url" name="logo_url" value={form.logo_url.startsWith("data:image/") ? "" : form.logo_url} onChange={update} placeholder="https://…" /></label>
          {form.logo_url && <div className="institution-logo-selection"><img className="institution-logo-preview" src={form.logo_url} alt="Institution logo preview" referrerPolicy="no-referrer" /><button className="btn btn-soft" type="button" onClick={() => setForm((current) => ({ ...current, logo_url: "" }))} disabled={busy || logoBusy}>Remove logo</button></div>}
          <label className="field-label">Address<input className="field" name="address" value={form.address} onChange={update} maxLength={500} /></label>
          <h2 className="wide">2. Administrator profile</h2>
          <label className="field-label">Administrator name<input className="field" name="adminName" value={form.adminName} onChange={update} minLength={2} maxLength={120} required autoComplete="name" /></label>
          <label className="field-label">Administrator email<input className="field" type="email" name="adminEmail" value={form.adminEmail} onChange={update} disabled={challengeBusy || busy} required autoComplete="email" /><small>Must use the same institution domain.</small></label>
          <label className="field-label">Password<input className="field" type="password" name="password" value={form.password} onChange={update} minLength={12} maxLength={72} required autoComplete="new-password" /></label>
          <label className="field-label">Confirm password<input className="field" type="password" name="confirm" value={form.confirm} onChange={update} minLength={12} maxLength={72} required autoComplete="new-password" /></label>
          <p className="footnote wide">Use at least 12 characters. No email containing credentials will be sent.</p>
          <h2 className="wide">3. Verify domain ownership</h2>
          <div className="field-label wide">
            <p>Ask the team that manages your institution’s DNS to add the TXT record shown here.</p>
            <div><button className="btn btn-soft" type="button" onClick={requestChallenge} disabled={busy || challengeBusy}>{challengeBusy ? "Preparing record…" : ownership ? "Generate a new record" : "Get DNS verification record"}</button></div>
            {ownership && <div className="institution-dns-record" role="status">
              <dl>
                <dt>Type</dt><dd>TXT</dd>
                <dt>Full record name</dt><dd><code>{ownership.record_name}</code></dd>
                <dt>Value</dt><dd><code>{ownership.record_value}</code></dd>
              </dl>
              <small>If your DNS provider appends the domain automatically, enter only the relative name. Keep this page open while the record is added. This challenge expires in {ownership.expires_in_hours} hours.</small>
            </div>}
          </div>
          {error && <p className="error-banner wide" role="alert">{error}</p>}
          <div className="wide"><button className="btn btn-primary" disabled={!ownership || busy || logoBusy || challengeBusy}>{busy ? "Checking DNS and submitting…" : logoBusy ? "Preparing logo…" : "Verify DNS and submit for review"}</button></div>
        </form>
      </>}
    </section>
  </main>;
}
