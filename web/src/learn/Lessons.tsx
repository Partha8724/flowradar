import { useEffect, useRef, useState } from "react";
import { Paywall, useCan } from "../components/Billing";
import Draw from "./Draw";
import { LESSONS, type Lesson, type Quiz } from "./lessonList";
import { finishLesson, useProgress } from "./progress";
import { BuildCandle, RiskTool } from "./Tools";

const chartHref = (l: Lesson) => `#/learn/BTC/1h/${l.chart}`;
export const nextLesson = (done: string[]) => LESSONS.find((l) => !done.includes(l.id));

/** The path: every lesson in order, with what is finished and what comes next. */
export function LessonPath() {
  const { done } = useProgress();
  const can = useCan("learn");
  const n = done.filter((d) => LESSONS.some((l) => l.id === d)).length, next = nextLesson(done);
  return (
    <div className="lpath">
      <div className="card lhero">
        <div className="grow">
          <h2>{n === 0 ? ("Start from zero") : n === LESSONS.length ? ("You finished every lesson") : ("Pick up where you left off")}</h2>
          <p className="muted">{"Each lesson takes about 2 minutes: one idea, one drawing, then a quick question."}</p>
          <div className="lbar2" role="progressbar" aria-valuenow={n} aria-valuemin={0} aria-valuemax={LESSONS.length}><i style={{ transform: `scaleX(${n / LESSONS.length})` }} /></div>
          <span className="small muted">{`${n} of ${LESSONS.length} done`}</span>
        </div>
        {next ? <a className="btn-white" href={`#/learn/lesson/${next.id}`}>{n === 0 ? ("Start lesson 1") : ("Continue")}</a>
          : <a className="btn-white" href="#/learn/practice">{"Practice now"}</a>}
      </div>
      <ol className="lcards">
        {LESSONS.map((l, i) => {
          const ok = done.includes(l.id), locked = !l.free && !can;
          return (
            <li key={l.id}>
              <a className={`card lcard ${ok ? "ok" : ""} ${next?.id === l.id ? "next" : ""}`} href={`#/learn/lesson/${l.id}`}>
                <span className="lnum" aria-hidden="true">{ok ? "✓" : i + 1}</span>
                <span className="grow"><b>{l.title}</b><small className="muted">{l.goal}</small></span>
                <small className={ok ? "up" : "muted"}>{ok ? ("Done") : locked ? ("Trial or Lite") : ""}</small>
              </a>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** One lesson: its steps, then its quiz, then what to do next. */
export function LessonPlayer({ id }: { id: string }) {
  const l = LESSONS.find((x) => x.id === id);
  const can = useCan("learn");
  const [at, setAt] = useState(0);
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => { setAt(0); }, [id]);
  useEffect(() => { top.current?.scrollIntoView?.({ block: "nearest" }); }, [at]);

  if (!l) return <p className="muted">{"This lesson was not found."} <a href="#/learn">{"All lessons"}</a></p>;
  const no = LESSONS.indexOf(l) + 1, after = LESSONS[no], total = l.steps.length + l.quiz.length, end = at >= total;
  if (!l.free && !can) {
    return (
      <div className="lplay">
        <a className="small" href="#/learn">{"All lessons"}</a>
        <h2>{l.title}</h2>
        <Paywall feature="learn" title={l.title} />
      </div>
    );
  }
  const go = (n: number) => { if (n >= total) finishLesson(l.id); setAt(n); };
  const step = l.steps[at], quiz = l.quiz[at - l.steps.length];
  return (
    <div className="lplay" ref={top}>
      <div className="row between"><a className="small" href="#/learn">{"All lessons"}</a><span className="small muted">{`Lesson ${no}`}</span></div>
      <h2>{l.title}</h2>
      <div className="ldots" aria-hidden="true">{Array.from({ length: total }, (_, i) => <i key={i} className={i < at ? "done" : i === at ? "on" : ""} />)}</div>
      {step && (
        <section className="card lstep" key={at}>
          {step.tool === "candle" ? <BuildCandle /> : step.tool === "risk" ? <RiskTool /> : step.d && <Draw d={step.d} />}
          <p className="ltext">{step.t}</p>
          <div className="row between">
            <button onClick={() => go(at - 1)} disabled={at === 0}>{"Back"}</button>
            <button className="primary lnext" onClick={() => go(at + 1)}>{"Next"}</button>
          </div>
        </section>
      )}
      {quiz && <QuizCard key={at} q={quiz} onNext={() => go(at + 1)} />}
      {end && (
        <section className="card lstep lend">
          <span className="lnum big" aria-hidden="true">✓</span>
          <h3>{"Lesson done"}</h3>
          <p className="ltext">{"Now see it on a real live chart, or go to the next lesson."}</p>
          <div className="row wrap" style={{ gap: 10, justifyContent: "center" }}>
            {l.chart && <a className="linkbtn" href={chartHref(l)}>{"See it on the live chart"}</a>}
            {after ? <a className="btn-white" href={`#/learn/lesson/${after.id}`}>{"Next: "}{after.title}</a>
              : <a className="btn-white" href="#/learn/practice">{"Practice now"}</a>}
          </div>
        </section>
      )}
    </div>
  );
}

function QuizCard({ q, onNext }: { q: Quiz; onNext: () => void }) {
  const [pick, setPick] = useState<number | null>(null);
  const right = pick === q.a;
  return (
    <section className="card lstep">
      {q.d && <Draw d={q.d} height={220} />}
      <p className="ltext"><b>{q.q}</b></p>
      <div className="lopts">
        {q.opts.map((o, i) => (
          <button key={i} disabled={pick !== null} className={pick === null ? "" : i === q.a ? "right" : i === pick ? "wrong" : ""} onClick={() => setPick(i)}>{o}</button>
        ))}
      </div>
      {pick !== null && (
        <div className="lwhy" role="status">
          <p><b className={right ? "up" : "down"}>{right ? ("Right!") : ("Not quite.")}</b> {q.why}</p>
          <button className="primary lnext" onClick={onNext}>{"Next"}</button>
        </div>
      )}
    </section>
  );
}
