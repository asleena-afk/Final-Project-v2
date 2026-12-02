import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ArrowRight, CalendarDays, Eye, ListChecks, OctagonAlert, Play, User, Users } from "lucide-react";
import "../landing.css";
import Logo from "../components/Logo";
import TourModal from "../components/TourModal";
import { useSession } from "../session";

// Landing page for visitors. Signed-in people skip it and go straight to the dashboard.
const QUOTES = [
  "Because “I’ll remember it” is not a project plan.",
  "Your tasks called. They want to be finished.",
  "Less “who was doing that?”, more “done”.",
  "Meetings end. Action items shouldn’t vanish with them.",
  "Plot twist: the deadline was real.",
  "Sticky notes are not a database.",
  "“Quick sync” is never quick. Track the actions anyway.",
  "Behind every great project is a very tired PM.",
  "Blocked? Say so. Don’t hide it.",
  "Status update: still green. Mostly.",
  "Your team is not a psychic. Track the tasks.",
  "Because your brain was not designed to be a task management database.",
  "Too many tasks. Too many meetings. Not enough coffee.",
  "A task without a deadline is just a dream with Wi-Fi.",
  "If it's not on the tracker, did it even happen?",
  "One meeting could have been an email. But here we are.",
  "Deadline approaching? Let's pretend we're surprised.",
  "Your memory is great. But let's not test it.",
  "Today's goal: Less chasing, more achieving.",
  "Behind every successful project is someone updating the tracker at 11:59 PM.",
];
const ROTATE_MS = 5500;

function randomQuoteIndex(excludingIndex = -1) {
  if (QUOTES.length < 2) return 0;

  let next = Math.floor(Math.random() * QUOTES.length);
  if (next === excludingIndex) {
    next = (next + 1 + Math.floor(Math.random() * (QUOTES.length - 1))) % QUOTES.length;
  }
  return next;
}

const TILES = [
  { cls: "t-indigo", Icon: Eye, title: "Look, don’t touch", text: "Anyone can view projects and tasks." },
  { cls: "t-blue", Icon: ListChecks, title: "Your tasks, your call", text: "Update status, blockers and notes on your own tasks." },
  { cls: "t-red", Icon: OctagonAlert, title: "Blocked? Say so.", text: "Flag it with a reason. Everyone can see it." },
  { cls: "t-orange", Icon: CalendarDays, title: "Deadlines in sight", text: "Calendar and “my day” show what is due." },
  { cls: "t-green", Icon: Users, title: "The PM runs the show", text: "The project manager runs the team and roles." },
];

// A random quote on arrival, then a new one every few seconds (no rotation if the device asks for less motion).
function useRotatingQuote() {
  const [i, setI] = useState(() => randomQuoteIndex());
  const [shown, setShown] = useState(true);
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return undefined;
    let swap;
    const timer = setInterval(() => {
      setShown(false);
      swap = setTimeout(() => {
        setI((n) => randomQuoteIndex(n));
        setShown(true);
      }, 400);
    }, ROTATE_MS);
    return () => { clearInterval(timer); clearTimeout(swap); };
  }, []);
  return [QUOTES[i], shown];
}

export default function Welcome() {
  const { signedIn, recovery } = useSession();
  const nav = useNavigate();
  const [quote, shown] = useRotatingQuote();
  const [tourOpen, setTourOpen] = useState(false);

  if (recovery) return <Navigate to="/reset-password" replace />;
  if (signedIn) return <Navigate to="/dashboard" replace />;

  const goSignIn = () => nav("/login");
  const goVisitor = () => nav("/dashboard");

  return (
    <div className="lp">
      <header className="lp-top">
        <div className="lp-brand"><Logo size={44} /><span>Task Meeting Tracker</span></div>
        <div className="lp-top-actions">
          <button type="button" className="lp-btn outline" onClick={() => setTourOpen(true)}><Play size={16} /> Take a tour</button>
          <button type="button" className="lp-btn primary" onClick={goSignIn}><User size={18} /> Sign in</button>
        </div>
      </header>

      <section className="lp-hero">
        <div className="lp-psst">psst, still tracking tasks in your head?</div>
        <h1 className="lp-quote" aria-live="off"><span className="lp-fade" style={{ opacity: shown ? 1 : 0 }}><span className="lp-hl">{quote}</span></span></h1>
        <p className="lp-sub">Turn meeting notes into tasks, owners and deadlines. Everyone can look around. Your team can update.</p>
        <div className="lp-cta">
          <button type="button" className="lp-btn primary lg" onClick={goSignIn}>Sign in <ArrowRight size={20} /></button>
          <button type="button" className="lp-btn outline lg" onClick={goVisitor}><Eye size={20} /> Peek as visitor</button>
          <button type="button" className="lp-btn outline lg" onClick={() => setTourOpen(true)}><Play size={18} /> Watch the quick tour</button>
        </div>
      </section>

      <section className="lp-tiles">
        {TILES.map(({ cls, Icon, title, text }) => (
          <div key={title} className={`lp-tile ${cls}`}>
            <Icon className="ghost" size={36} strokeWidth={2} aria-hidden="true" />
            <h3>{title}</h3>
            <p>{text}</p>
          </div>
        ))}
      </section>

      <section className="lp-peek">
        <p className="lp-psst lp-peek-title">Project numbers? Blurred until you step inside.</p>
        <div className="lp-peek-row" aria-hidden="true">
          {TILES.map(({ cls, title }) => (
            <div key={title} className={`lp-peek-tile ${cls}`}><i /><b /></div>
          ))}
        </div>
      </section>

      <p className="lp-note">Accounts are by invitation from a project manager. Not invited yet? Peek as a visitor.</p>

      {tourOpen && <TourModal onClose={() => setTourOpen(false)} onSignIn={goSignIn} onVisitor={goVisitor} />}
    </div>
  );
}
