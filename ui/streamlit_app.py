"""Person C: Streamlit UI.

Run: streamlit run ui/streamlit_app.py
"""
import sys
import shutil
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from app import config, pipeline, render  # noqa: E402
from app.match import strength  # noqa: E402
from app.store import get_store  # noqa: E402
from ui.upload import add_uploaded_files  # noqa: E402

st.set_page_config(page_title="Job Application Assistant", page_icon="📄", layout="wide")
ss = st.session_state

# One private collection per browser session.
if "session_id" not in ss:
    ss.session_id = "u_" + uuid.uuid4().hex[:12]
    ss.store = get_store(ss.session_id)
    ss.workdir = Path(tempfile.mkdtemp(prefix="jobapp_"))
    ss.upload_key = uuid.uuid4().hex
store = ss.store

# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Settings")
    st.caption(f"Model: **{config.LLM_PROVIDER}** · {config.LLM_MODEL if config.LLM_PROVIDER != 'mock' else 'offline rules'}")
    st.caption(f"Vector store: **{type(store).__name__}** · {store.count()} chunks")
    st.subheader("Your details")
    name = st.text_input("Full name", ss.get("name", ""))
    contact = st.text_input("Contact line", ss.get("contact", ""), placeholder="email | phone | city | LinkedIn")
    if name != ss.get("name", "") or contact != ss.get("contact", ""):
        ss.pop("resume", None)
        ss.pop("letter", None)
    ss.name, ss.contact = name, contact

    st.subheader("Template")
    choices = {p.stem.replace("resume_", "").title(): p for p in render.list_templates("resume")}
    template = choices[st.selectbox("Resume template", list(choices))]
    covers = {p.stem.replace("cover_", "").title(): p for p in render.list_templates("cover")}
    cover_template = covers[st.selectbox("Cover letter template", list(covers))]

    if st.button("🗑️ Delete my documents"):
        store.reset()
        shutil.rmtree(ss.workdir, ignore_errors=True)
        ss.workdir = Path(tempfile.mkdtemp(prefix="jobapp_"))
        ss.upload_key = uuid.uuid4().hex
        for k in ("reqs", "matches", "cov", "resume", "letter", "analyzed_posting"):
            ss.pop(k, None)
        st.rerun()

st.title("📄 Job Application Assistant")
st.caption("Upload documents, compare evidence with a job posting, and export a tailored draft. "
           "Check every claim before applying.")

tab1, tab2, tab3 = st.tabs(["1 · Your documents", "2 · Job match", "3 · Resume & cover letter"])

# ---------------- 1. documents ----------------
with tab1:
    files = st.file_uploader("CV, coursework, project write-ups (PDF, DOCX, TXT, MD)",
                             type=["pdf", "docx", "txt", "md"], accept_multiple_files=True,
                             key=ss.upload_key)
    if st.button("Add to my profile", type="primary", disabled=not files):
        with st.spinner("Reading and indexing..."):
            added, problems = add_uploaded_files(
                store, ((f.getvalue(), f.name) for f in files)
            )
        if added:
            for key in ("reqs", "matches", "cov", "resume", "letter", "analyzed_posting"):
                ss.pop(key, None)
            st.success(f"Added {added} new pieces of experience. Run the job match again to use them.")
        elif not problems:
            st.info("These documents are already in your profile, or contain no extractable experience.")
        for problem in problems:
            st.warning(problem)
    chunks = store.all_chunks()
    if chunks:
        st.subheader(f"Your experience ({len(chunks)} pieces)")
        st.dataframe(pd.DataFrame([c.model_dump() for c in chunks])[["section", "role", "text", "source_doc", "id"]],
                     width="stretch", hide_index=True)

# ---------------- 2. job match ----------------
with tab2:
    posting = st.text_area("Paste the job posting", height=250, key="posting")
    if "matches" in ss and posting != ss.get("analyzed_posting"):
        for key in ("reqs", "matches", "cov", "resume", "letter", "analyzed_posting"):
            ss.pop(key, None)
        st.info("Posting changed. Run Analyze again to refresh the match.")
    if st.button("Analyze", type="primary", disabled=not posting or store.count() == 0):
        with st.spinner("Reading the posting and searching your experience..."):
            ss.reqs, ss.matches, ss.cov = pipeline.analyze(store, posting)
        ss.analyzed_posting = posting
        ss.pop("resume", None)
        ss.pop("letter", None)
    if store.count() == 0:
        st.info("Add your documents in step 1 first.")
    if "matches" in ss:
        r, cov = ss.reqs, ss.cov
        st.subheader(f"{r.title}" + (f" · {r.company}" if r.company else ""))
        c1, c2, c3 = st.columns(3)
        c1.metric("Must-haves covered", f"{cov['must_have']:.0%}")
        c2.metric("All requirements covered", f"{cov['overall']:.0%}")
        c3.metric("Gaps", len(cov["gaps"]))
        # "alternative": a tool listed as an option next to one the person has ("AWS, GCP, or Azure").
        rows = [{"": {"covered": "✅", "weak": "⚠️", "gap": "❌", "alternative": "➖"}[strength(m)],
                 "Requirement": m.requirement,
                 "Type": m.kind.replace("_", " "), "Score": round(m.score, 2),
                 "Best evidence": (f"Not needed: you have {m.alternative_to}" if m.alternative_to
                                   else m.chunks[0].text if (m.chunks and strength(m) != "gap") else "—")}
                for m in ss.matches]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        if cov.get("weak"):
            st.info("Related experience to review: " + ", ".join(cov["weak"]) +
                    ". It is not yet strong enough to claim the requirement is met.")
        if cov["gaps"]:
            missing = [gap for gap in cov["gaps"] if gap not in cov.get("weak", [])]
            if missing:
                st.warning("**No supporting evidence found in uploaded documents:** " + ", ".join(missing) +
                           ". Add a document if you have this experience.")

# ---------------- 3. outputs ----------------
with tab3:
    if "matches" not in ss:
        st.info("Run the job match in step 2 first.")
    else:
        b1, b2 = st.columns(2)
        if b1.button("Generate resume", type="primary"):
            with st.spinner("Writing your resume..."):
                ss.resume, ss.warnings, ss.kw = pipeline.build_resume(store, ss.reqs, ss.matches, name, contact)
        if b2.button("Generate cover letter"):
            with st.spinner("Writing your cover letter..."):
                ss.letter = pipeline.build_cover_letter(store, ss.reqs, ss.matches, name, contact)

        def pdf_bytes(docx_bytes: bytes) -> bytes:
            # Do not cache CV/PDF bytes in a process-wide cache after deletion.
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "doc.docx"
                p.write_bytes(docx_bytes)
                return render.to_pdf(p).read_bytes()

        def downloads(docx_path: Path, label: str):
            d1, d2 = st.columns(2)
            data = docx_path.read_bytes()
            d1.download_button(f"⬇️ {label} (.docx)", data, docx_path.name,
                               "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            try:
                d2.download_button(f"⬇️ {label} (.pdf)", pdf_bytes(data), docx_path.stem + ".pdf", "application/pdf")
            except Exception as e:
                d2.caption(f"PDF not available here: {e}")

        if "resume" in ss:
            res = ss.resume
            st.subheader("Tailored resume")
            k1, k2 = st.columns(2)
            k1.metric("Keyword match: original documents", f"{ss.kw['before']['score']:.0%}")
            k2.metric("Keyword match: tailored resume", f"{ss.kw['after']['score']:.0%}",
                      f"{ss.kw['after']['score'] - ss.kw['before']['score']:+.0%}")
            for w in ss.warnings:
                st.warning(w)
            by_id = {c.id: c for c in store.all_chunks()}
            ids = list(dict.fromkeys(b.source_id for e in res.experience for b in e.bullets))
            citations = {source_id: f"S{i}" for i, source_id in enumerate(ids, 1)}
            st.markdown(f"**Summary.** {res.summary}")
            for e in res.experience:
                st.markdown(f"**{e.role}**" + (f" — {e.org}" if e.org else "") + (f"  ·  _{e.dates}_" if e.dates else ""))
                for b in e.bullets:
                    src = by_id.get(b.source_id)
                    ref = citations[b.source_id]
                    st.markdown(f"- {b.text} **[{ref}]**")
                    with st.expander(f"View [{ref}] source"):
                        if src:
                            st.caption(f"{src.source_doc} · {src.role} · {src.date}")
                            st.write(src.text)
                        else:
                            st.warning("Original source is no longer available.")
            st.markdown("**Skills.** " + ", ".join(res.skills))
            out = render.render_resume(res, template, ss.workdir / "resume.docx", sources=by_id)
            downloads(out, "Resume")

        if "letter" in ss:
            st.subheader("Cover letter")
            for p in ss.letter.paragraphs:
                st.write(p)
            out = render.render_cover_letter(ss.letter, cover_template, ss.workdir / "cover_letter.docx")
            downloads(out, "Cover letter")
