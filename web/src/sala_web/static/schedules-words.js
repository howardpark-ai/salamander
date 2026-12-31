"use strict";
/* What a row of the Jobs page says in the language in use. In English every text is the server's own (`plain`, `when`,
   `result.text`, `summary`), untouched. In Korean it is built here: the schedule from `plain_parts` (the server's reading as data,
   schedules.py `read_schedule`), a run time from its `when` and `iso`, and the description from the owner's file (`summary_ko`),
   else, for a job this repo ships, from the table, else the English one. Whatever has no Korean shows as the server wrote it.
   `tl` and `SalaI18n` come from i18n.js. */
const scheduleWords = (() => {
const korean = () => SalaI18n.lang === "ko";
/* the jobs this repo ships a unit for */
const SHIPPED = {
  "machine-follow": "sch.job.machineFollow",
  "machine-health": "sch.job.machineHealth",
  "machine-readings": "sch.job.machineReadings",
  "release-daily": "sch.job.releaseDaily",
  "sala-bg-agents": "sch.job.bgAgents",
  "sala-briefing-aws-limit": "sch.job.briefingAwsLimit",
  "sala-briefing-defunct": "sch.job.briefingDefunct",
  "sala-briefing-release": "sch.job.briefingRelease",
  "sala-briefing-summary-lean": "sch.job.briefingSummary",
  "sala-heartbeat": "sch.job.heartbeat",
  "sala-pr-watcher-cleanup": "sch.job.prWatcherCleanup",
  "sala-test-trim": "sch.job.testTrim",
  "sala-timings-refresh": "sch.job.timingsRefresh",
  "sala-watch": "sch.job.watch",
  "sala-web-usage-count": "sch.job.usageCount",
};
const SPAN = { sec: "sch.p.span.sec", min: "sch.p.span.min", hour: "sch.p.span.hour", day: "sch.p.span.day" };
const EVERY = { sec: "sch.p.every.sec", min: "sch.p.every.min", hour: "sch.p.every.hour", day: "sch.p.every.day" };
const span = (s) => tl(SPAN[s.unit], { n: s.n });
/* 0 = Monday; 2024-01-01 was one */
const dayName = (d, weekday) => new Intl.DateTimeFormat(SalaI18n.locale(), { weekday, timeZone: "UTC" }).format(Date.UTC(2024, 0, 1 + d));

/* "2026-12-22" as the language writes a date */
const longDate = (date) => new Intl.DateTimeFormat(SalaI18n.locale(), { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" })
  .format(new Date(date + "T00:00:00Z"));

function onDays(days, times) {
  const is = (...want) => days.join() === want.join();
  if (days.length === 7) return tl("sch.p.daily", { times });
  if (is(0, 1, 2, 3, 4)) return tl("sch.p.weekdays", { times });
  if (is(5, 6)) return tl("sch.p.weekend", { times });
  const names = days.map((d) => dayName(d, days.length === 1 ? "long" : "short"));
  return tl("sch.p.weekly", { days: names.join("\u00b7"), times });
}

const AT = { boot: "sch.p.atBoot", logon: "sch.p.atLogon", event: "sch.p.event", demand: "sch.p.demand" };

function one(p) {
  const times = (p.times || []).join(", ");
  let words;
  if (p.kind === "days") words = onDays(p.days, times);
  else if (p.kind === "month") words = tl("sch.p.monthly", { day: p.day, times });
  else if (p.kind === "monthstep") words = tl("sch.p.monthStep", { day: p.day, n: p.n, times });
  else if (p.kind === "date") words = tl("sch.p.date", { date: longDate(p.date), time: p.time });
  else if (p.kind === "once") words = tl(p.from === "start" ? "sch.p.onceStart" : "sch.p.once", { span: span(p.span) });
  else if (p.kind === "afterRun") words = tl("sch.p.afterRun", { span: span(p.span) });
  else if (p.kind === "every") {
    const at = (p.at || []).join(", ");
    if (p.n === 1 && p.unit === "hour") words = at ? tl("sch.p.hourlyAt", { at }) : tl("sch.p.hourly");
    else {
      words = p.n === 1 && p.unit === "day" ? tl("sch.p.everyDay") : tl(EVERY[p.unit], { n: p.n });
      if (at) words = `${words} (${at})`;
    }
  } else if (Object.hasOwn(AT, p.kind)) words = tl(AT[p.kind]);
  else return null;   // a shape a newer server sends: the English shows
  return p.first ? tl(p.from === "start" ? "sch.p.firstStart" : "sch.p.first", { words, span: span(p.first) }) : words;
}

function schedule(t) {
  const parts = t.plain_parts;
  if (!korean() || !parts || !parts.length) return t.plain;
  /* several lines for the same days ("every day at 10:00; every day at 12:00") read as one with all the times */
  const merged = [];
  for (const p of parts) {
    const same = p.kind === "days" && merged.find((m) => m.kind === "days" && m.days.join() === p.days.join());
    if (same) same.times = [...same.times, ...p.times].sort();
    else merged.push({ ...p });
  }
  const words = merged.map(one);
  return words.every(Boolean) ? words.join("; ") : t.plain;
}

const NEAR = { today: "sch.t.today", tomorrow: "sch.t.tomorrow", yesterday: "sch.t.yesterday" };
/* a run time: the server's `when` ("today 08:45", "Sun Nov 8th 05:17"); in Korean the day word, or the date read off `iso`,
   which is already in the server's zone */
function time(t) {
  const en = t.when || String(t.text).replace(/ \S+$/, "");
  if (!korean()) return en;
  const near = /^(today|tomorrow|yesterday) (\d\d:\d\d)$/.exec(en);
  if (near) return tl(NEAR[near[1]], { time: near[2] });
  const iso = /^(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d)/.exec(t.iso || "");
  if (!iso) return en;
  const date = new Intl.DateTimeFormat(SalaI18n.locale(), { month: "long", day: "numeric", weekday: "short", timeZone: "UTC" })
    .format(Date.UTC(+iso[1], +iso[2] - 1, +iso[3]));
  return date + " " + iso[4];
}

/* the last run's result: systemd's own reason word (exit-code, timeout) stays as it is */
function result(r) {
  if (!korean() || !r.text) return r.text;
  if (r.state === "running") return tl("sch.res.running");
  if (r.state === "never") return tl("sch.when.never");
  if (r.state !== "failed") return r.text;
  const reason = r.text.replace(/^failed: /, "").replace(/exit status (\d+)/, (_, n) => tl("sch.res.exit", { n }));
  return tl("sch.res.failed", { reason });
}

function description(t) {
  const en = t.summary || t.description || "";
  if (!korean()) return en;
  const name = t.name.replace(/\.timer$/, "");
  return t.summary_ko || (Object.hasOwn(SHIPPED, name) ? tl(SHIPPED[name]) : en);
}

return { schedule, time, result, description };
})();
