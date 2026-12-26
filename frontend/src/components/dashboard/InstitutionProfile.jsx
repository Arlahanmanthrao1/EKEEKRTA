import { useEffect, useState } from "react";
import { apiFetch } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { prepareInstitutionLogo } from "../../pages/InstitutionRegistration";

export default function InstitutionProfile() {
  const { refreshUser } = useAuth();
  const [form, setForm] = useState(null);
  const [domain, setDomain] = useState("");
  const [institutionType, setInstitutionType] = useState("university");
  const [loginAddress, setLoginAddress] = useState(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [logoBusy, setLogoBusy] = useState(false);
  useEffect(() => { apiFetch("/institutions/current").then((value) => {
    setDomain(value.email_domain);
    setInstitutionType(value.institution_type || "university");
    setForm({ name: value.name, email: value.email || "", logo_url: value.logo_url || "", address: value.address || "" });
  }).catch((err) => setError(err.message)); }, []);
  useEffect(() => { apiFetch("/institutions/current/login-address").then(setLoginAddress).catch((err) => setError(err.message)); }, []);
  const uploadLogo = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError("");
    setSaved(false);
    setLogoBusy(true);
    try {
      const logo = await prepareInstitutionLogo(file);
      setForm(current => ({ ...current, logo_url: logo }));
    } catch (err) { setError(err.message); }
    finally { setLogoBusy(false); }
  };
  const submit = async (event) => {
    event.preventDefault(); setBusy(true); setError(""); setSaved(false);
    try {
      await apiFetch("/institutions/current", { method: "PATCH", body: JSON.stringify({ ...form, logo_url: form.logo_url || null, address: form.address || null }) });
      await refreshUser();
      setSaved(true);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  return <section className="card panel-card"><h2 className="section-title">Institution profile</h2>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {!form ? <p>Loading institution profile…</p> : <>
      <p>Registered email domain: <strong>@{domain}</strong>. All accounts belong to this institution.</p>
      <p>Institution type: <strong>{institutionType === "training_institution" ? "Training institution" : "University"}</strong>. This selection controls which institution-level integrations are available.</p>
      {loginAddress && <div className="institution-login-address">
        <h3>Institution login address</h3><code>{loginAddress.url}</code>
        <p>{loginAddress.configured ? "Configured in EKEEKRTA. Your domain administrator must also complete the hosting and DNS setup; this status does not check public availability." : "Not connected yet. Ask your domain administrator to connect this address, then have the platform operator enable your institution portal."}</p>
      </div>}
      {form.logo_url && <img className="institution-logo-preview" src={form.logo_url} alt={`${form.name} logo`} referrerPolicy="no-referrer" />}
      <form className="form-grid" onSubmit={submit}>
        {[["name", "Institution name", "text"], ["email", "Official contact email", "email"], ["address", "Address", "text"]].map(([key, label, type]) => <label className="field-label" key={key}>{label}<input className="field" type={type} value={form[key]} required={key === "name" || key === "email"} onChange={(event) => { setSaved(false); setForm({ ...form, [key]: event.target.value }); }} /></label>)}
        <div className="field-label institution-logo-upload"><span>Institution logo</span><label className="logo-file-button">
          <input type="file" accept="image/png,image/jpeg,image/webp" onChange={uploadLogo} disabled={busy || logoBusy} /><span>{logoBusy ? "Optimizing logo…" : "Choose logo image"}</span>
        </label>{form.logo_url && <button className="btn btn-soft" type="button" disabled={busy || logoBusy} onClick={() => { setSaved(false); setForm({ ...form, logo_url: "" }); }}>Remove logo</button>}</div>
        <label className="field-label">Or use a hosted HTTPS logo URL<input className="field" type="url" maxLength={2048}
          value={form.logo_url.startsWith("data:image/") ? "" : form.logo_url} disabled={busy || logoBusy}
          onChange={(event) => { setSaved(false); setForm({ ...form, logo_url: event.target.value }); }} /></label>
        {saved && <p className="success-banner wide" role="status">Institution details saved.</p>}
        <div className="wide"><button className="btn btn-primary" disabled={busy || logoBusy}>{busy ? "Saving…" : "Save institution details"}</button></div>
      </form></>}
  </section>;
}
