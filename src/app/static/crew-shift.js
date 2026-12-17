// Shared shift and queue layout. The tour opens the same screen with a preselected staff member.
import { h } from "./api.js";
import { dutyIcon, icon } from "./crew-icons.js";

const link = (name, label, symbol) => {
  const el = document.getElementById("links").content.querySelector("." + name).cloneNode();
  el.append(icon(symbol), label);
  return el;
};

function journeyDate(trip, lang) {
  return new Date(trip.date + "T12:00").toLocaleDateString(lang + "-IN-u-nu-latn", { day: "numeric", month: "short" });
}

function ticket(trip, lang) {
  const rail = trip.mode === "rail";
  const [from, to] = trip.route.split(" to ");
  return h("section", { class: "ticket " + trip.mode },
    h("div", { class: "service" }, icon(rail ? "train" : "plane"), trip.name),
    h("div", { class: "destination", role: "img", "aria-label": trip.route }, from, icon("arrow"), to),
    h("time", { datetime: trip.date, text: journeyDate(trip, lang) }));
}

const identity = (person, role) => h("span", { class: "identity" },
  h("span", { class: "avatar" }, dutyIcon(person.desk)),
  h("span", { class: "person" }, h("b", { text: person.name }), h("span", { text: role })));

export function shiftView({ state, T, deskName, choose, change, setDesks, refresh, story }) {
  const role = p => state.lang === "en" ? p.role : deskName(p.desk);
  const tour = () => h("aside", { class: "tour-note" },
    link("tour", T("tour"), "play"), h("p", { text: T("tour_hint") }));

  function picker() {
    const people = state.staff.filter(p => p.trip_id && state.content.trips[p.trip_id]);
    const trips = [...new Set(people.map(p => p.trip_id))].map(id => state.content.trips[id]);
    const title = h("h1", { text: T("pick_title") });
    if (state.lang === "en") title.replaceChildren("Choose your ", h("em", { text: "shift" }));
    const tabs = h("div", { class: "journeys", role: "group", "aria-label": T("journey") });
    const preview = h("div", { class: "preview", "aria-live": "polite" });
    const roster = h("div", { class: "who-list" }, people.map(p =>
      h("button", { class: "who-btn", type: "button", "data-staff": p.id, "data-trip": p.trip_id,
        onclick: () => choose(p) }, identity(p, role(p)), icon("right"))));
    function select(trip) {
      state.tripId = trip.id;
      for (const b of tabs.children) b.setAttribute("aria-pressed", String(b.dataset.trip === trip.id));
      for (const b of roster.children) b.hidden = b.dataset.trip !== trip.id;
      preview.replaceChildren(ticket(trip, state.lang));
    }
    for (const trip of trips) {
      const date = journeyDate(trip, state.lang);
      const code = trip.id.split("-")[0];
      tabs.append(h("button", { type: "button", "data-trip": trip.id, "aria-label": trip.name + ", " + date,
        onclick: () => select(trip) }, icon(trip.mode === "rail" ? "train" : "plane"),
        h("span", {}, code, h("small", { text: date }))));
    }
    select(trips.find(t => t.id === state.tripId) || trips[0]);
    return h("div", { class: "pick" },
      h("div", { class: "intro" }, title, h("p", { class: "hint", text: T("pick_hint") })),
      h("div", { class: "split" }, h("section", { class: "journey-choice" }, tabs, preview),
        h("section", { class: "roster" }, h("h2", {}, icon("group"), T("roster")), roster)),
      !story && tour());
  }

  function queue(alerts) {
    const trip = state.content.trips[state.me.trip_id];
    const me = state.me;
    const side = h("aside", { class: "shift" }, ticket(trip, state.lang),
      h("div", { class: "who" }, identity(me, role(me)), h("button", { id: "change", type: "button",
        onclick: change }, icon("switch"), T("change"))), alerts, !story && tour());
    const filter = (all) => h("button", { type: "button", id: all ? "seg-all" : "seg-mine",
      "aria-pressed": String(state.allDesks === all), onclick: () => setDesks(all) }, T(all ? "all_desks" : "my_desk"));
    return h("div", { class: "split queue" }, side, h("section", { class: "work" },
      h("div", { class: "work-head" }, h("h1", { text: T("inbox") }),
        h("button", { class: "refresh", type: "button", id: "refresh", "aria-label": T("refresh"), onclick: refresh },
          h("time", { id: "sync" }), icon("again"))),
      h("div", { class: "seg", role: "group", "aria-label": T("inbox") }, filter(false), filter(true)),
      h("p", { class: "net", id: "net", role: "status", hidden: !state.offline || !state.synced, text: T("offline") }),
      h("div", { class: "list", id: "list" })));
  }

  function empty(kind) {
    const box = h("section", { class: "empty", id: "empty" }, h("span", { class: "empty-icon" }, icon("inbox")),
      h("h2", { text: T("no_jobs") }));
    if (kind === "finished") {
      box.replaceChildren(h("span", { class: "empty-icon" }, icon("checks")), h("h2", { text: T("resolved") }));
    } else if (kind === "other") {
      box.append(h("p", { text: T("more_jobs") }),
        h("button", { class: "see-all", type: "button", onclick: () => setDesks(true) }, T("all_desks"), icon("arrow")));
    } else if (story) {
      box.append(h("p", { text: T("empty_story") }));
    } else {
      const passenger = link("passenger", T("passenger"), "external");
      const url = new URL(passenger.getAttribute("href"), location.href);
      url.searchParams.set("trip", state.me.trip_id);
      url.searchParams.set("lang", state.lang);
      passenger.href = url;
      box.append(h("p", { text: T("empty_hint") }), passenger);
    }
    return box;
  }
  return { picker, queue, empty };
}
