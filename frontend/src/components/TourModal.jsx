import { useEffect, useRef, useState } from "react";
import { ArrowRight, Pause, Play, X } from "lucide-react";
import Logo from "./Logo";

// Quick tour popup for the landing page. Plays through blurred screenshots of the app.
// The screenshots live in frontend/public/tour/ (names and project details are blurred).
const STEP_MS = 5500;

const SLIDES = [
  { label: "Dashboard", title: "Look around freely", text: "As a visitor you can see every project and task in read-only mode. No account needed.", img: "/tour/dashboard.jpg", alt: "The dashboard with project totals, task status and today's tasks (names blurred)", origin: "20% 20%" },
  { label: "Calendar", title: "Deadlines in sight", text: "Switch to monthly view and see what is due today and this week.", img: "/tour/calendar.jpg", alt: "The monthly calendar with task deadlines (task names blurred)", origin: "50% 40%" },
  { label: "All Projects", title: "Every project at a glance", text: "One card per project, with its PM, team size and a green, amber or red health tag.", img: "/tour/projects.jpg", alt: "The All Projects page with one card per project (names blurred)", origin: "30% 30%" },
  { label: "Team", title: "See who does what", text: "Roles, tasks and progress for each project. Only the project manager can change them.", img: "/tour/team.jpg", alt: "The Team page with members, roles and progress (names blurred)", origin: "30% 20%" },
  { label: "Meetings", badge: "PM view only", title: "Meetings, summarised", text: "Meeting notes, summaries and the tasks created from them. Private to the project manager.", img: "/tour/meetings.jpg", alt: "The Meetings page listing meetings with summary status and task counts. Project manager view, names blurred.", origin: "30% 20%" },
  { label: "Logs", badge: "Signed-in project members", title: "Who changed what", text: "Any signed-in project member can view activity for their projects, including who changed what and when.", img: "/tour/logs.jpg", alt: "The Logs page listing activity for a member's projects. Names blurred.", origin: "30% 20%" },
  { label: "Ready?", title: "Ready when you are", text: "Accounts are by invitation from a project manager. Not invited yet? Keep browsing as a visitor.", img: null },
];
const LAST = SLIDES.length - 1;

const prefersReducedMotion = () => typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

export default function TourModal({ onClose, onSignIn, onVisitor }) {
  const reduce = useRef(prefersReducedMotion()).current;
  const [step, setStep] = useState(0);
  const [p, setP] = useState(0); // progress of the current step, 0 to 1
  const [playing, setPlaying] = useState(!reduce);
  const dialogRef = useRef(null);

  // Focus the dialog, lock page scroll, and give focus back when it closes.
  useEffect(() => {
    const opener = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialogRef.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      opener?.focus?.();
    };
  }, []);

  // Auto-advance, like a short video. Stops on the last step.
  useEffect(() => {
    if (!playing || step === LAST) return undefined;
    const id = setInterval(() => setP((v) => v + 100 / STEP_MS), 100);
    return () => clearInterval(id);
  }, [playing, step]);
  useEffect(() => {
    if (p >= 1) { setStep((s) => Math.min(s + 1, LAST)); setP(0); }
  }, [p]);

  const go = (n) => { setStep(Math.max(0, Math.min(n, LAST))); setP(0); };
  const slide = SLIDES[step];
  const onKeyDown = (e) => { if (e.key === "Escape") onClose(); };

  return (
    <div className="tour-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }} onKeyDown={onKeyDown}>
      <div className="tour-dialog" role="dialog" aria-modal="true" aria-labelledby="tour-title" tabIndex={-1} ref={dialogRef}>
        <div className="tour-head">
          <div className="tour-segs" aria-hidden="true">
            {SLIDES.map((s, i) => (
              <div key={s.label} className="tour-seg">
                <i style={{ width: i < step || (i === step && step === LAST) ? "100%" : i === step ? `${Math.round(p * 100)}%` : "0%" }} />
              </div>
            ))}
          </div>
          <div className="tour-meta">
            <span className="tour-label">{slide.label}</span>
            <span className="tour-count">Step {step + 1} of {SLIDES.length}</span>
            <button type="button" className="tour-x" onClick={onClose} aria-label="Close tour"><X size={20} /></button>
          </div>
        </div>

        <div className="tour-stage">
          {slide.badge && <span className="tour-badge">{slide.badge}</span>}
          {slide.img ? (
            <img src={slide.img} alt={slide.alt} style={reduce ? undefined : { transformOrigin: slide.origin, transform: `scale(${1 + 0.06 * p})` }} />
          ) : (
            <div className="tour-end">
              <Logo size={84} />
              <div className="tour-end-title">That's the tour.</div>
              <div className="tour-end-sub">Sign in if you're on a project team, or keep looking around.</div>
            </div>
          )}
        </div>

        <div className="tour-body">
          <h2 id="tour-title">{slide.title}</h2>
          <p>{slide.text}</p>
          <div className="tour-actions">
            <div className="tour-left">
              <button type="button" className="lp-btn outline sm" onClick={onClose}>Skip tour</button>
              {step < LAST && (
                <button type="button" className="tour-round" onClick={() => setPlaying((v) => !v)} aria-label={playing ? "Pause tour" : "Play tour"}>
                  {playing ? <Pause size={16} /> : <Play size={16} />}
                </button>
              )}
            </div>
            <div className="tour-right">
              {step > 0 && <button type="button" className="lp-btn outline" onClick={() => go(step - 1)}>Back</button>}
              {step < LAST ? (
                <button type="button" className="lp-btn primary" onClick={() => go(step + 1)}>Next</button>
              ) : (
                <>
                  <button type="button" className="lp-btn outline" onClick={onVisitor}>Keep browsing</button>
                  <button type="button" className="lp-btn primary" onClick={onSignIn}>Sign in <ArrowRight size={18} /></button>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
