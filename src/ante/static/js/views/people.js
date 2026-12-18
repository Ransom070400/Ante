/** People view: see, correct and delete what Reachy remembers, and what it is waiting to say. */

import {
  deleteErrand,
  deleteFact,
  deleteNote,
  describeError,
  forgetPerson,
  listPeople,
  renamePerson,
  saveFact,
  saveNote,
  untilReady,
} from "../api.js";
import { h } from "../ui.js";
import { confirmDialog } from "../components/confirm-dialog.js";

export async function mountPeopleView({ outlet, signal }) {
  const status = h("p", { class: "settings-status", role: "status", "aria-live": "polite" });
  const content = h("div", { class: "people-list" }, h("p", { class: "settings-hint" }, "Loading…"));
  outlet.replaceChildren(
    h(
      "section",
      { class: "view view--people" },
      h(
        "header",
        { class: "view-header" },
        h("h1", { class: "view-title" }, "People"),
        h("p", { class: "view-subtitle" }, "What Reachy remembers. Correct or delete anything here.")
      ),
      status,
      content
    )
  );

  /** Run a change, then show the state the server returns. */
  async function apply(request, doneText) {
    status.classList.remove("is-error");
    status.textContent = "Saving…";
    content.inert = true;
    try {
      const payload = await request();
      if (signal.aborted) return;
      render(payload);
      status.textContent = doneText;
    } catch (error) {
      if (signal.aborted) return;
      status.textContent = describeError(error);
      status.classList.add("is-error");
    } finally {
      content.inert = false;
    }
  }

  function render({ available, people, notes, errands }) {
    content.replaceChildren(
      ...people.map((person) => personSection(person, apply, signal)),
      ...(people.length
        ? []
        : [
            section(
              "Nobody yet",
              h(
                "p",
                { class: "settings-hint" },
                available
                  ? "Ask Reachy to remember your face, and you will appear here."
                  : "Reachy's camera is off, so it cannot recognise people."
              )
            ),
          ]),
      section(
        "General notes",
        h("p", { class: "settings-hint" }, "Reachy uses these with everyone, so keep names and private things out."),
        ...notes.map((note) =>
          editableRow(note.text, {
            save: (text) => apply(() => saveNote(text, note.id), "Note changed."),
            remove: () => apply(() => deleteNote(note.id), "Note deleted."),
          })
        ),
        addForm("Add a note", (text) => apply(() => saveNote(text), "Note added."))
      ),
      section(
        "Reminders and messages",
        ...(errands.length
          ? errands.map((errand) =>
              row(
                errand.text,
                errand.due ? `Reminder, ${errand.due}` : `Message for ${errand.name}`,
                button("Delete", () => apply(() => deleteErrand(errand.id), "Deleted."))
              )
            )
          : [h("p", { class: "settings-hint" }, "Nothing waiting. Try “Reachy, remind me to stretch in ten minutes.”")])
      )
    );
  }

  try {
    const payload = await untilReady(listPeople, signal);
    if (!signal.aborted) render(payload);
  } catch (error) {
    if (signal.aborted) return;
    content.replaceChildren();
    status.textContent = describeError(error);
    status.classList.add("is-error");
  }
}

function personSection(person, apply, signal) {
  const heading = h("h2", { class: "settings-section-title" }, person.name);
  const header = h(
    "div",
    { class: "people-header" },
    heading,
    h(
      "div",
      { class: "people-actions" },
      button("Rename", () =>
        header.replaceWith(
          editForm(person.name, `New name for ${person.name}`, {
            save: (name) => apply(() => renamePerson(person.id, name), `Now called ${name}.`),
            cancel: (form) => form.replaceWith(header),
          })
        )
      ),
      button("Forget", async () => {
        const confirmed = await confirmDialog({
          title: `Forget ${person.name}?`,
          message: "This deletes their face, everything remembered about them, and any messages and reminders for them. It can't be undone.",
          confirmLabel: "Forget",
          danger: true,
          signal,
        });
        if (confirmed) await apply(() => forgetPerson(person.id), `${person.name} has been forgotten.`);
      })
    )
  );
  return h(
    "section",
    { class: "settings-section" },
    header,
    person.facts.length ? null : h("p", { class: "settings-hint" }, "Nothing remembered yet."),
    person.facts.map((fact) =>
      editableRow(fact.text, {
        save: (text) => apply(() => saveFact(person.id, text, fact.id), "Changed."),
        remove: () => apply(() => deleteFact(person.id, fact.id), "Deleted."),
      })
    ),
    addForm(
      `Add something about ${person.name}`,
      (text) => apply(() => saveFact(person.id, text), "Added."),
      "For a birthday wish, write it like “Birthday: 12 May”."
    )
  );
}

function section(title, ...children) {
  return h("section", { class: "settings-section" }, h("h2", { class: "settings-section-title" }, title), children);
}

function button(label, onclick) {
  return h("button", { type: "button", class: "btn btn--ghost", onclick }, label);
}

function row(text, detail, ...buttons) {
  return h(
    "div",
    { class: "settings-tool-space" },
    h(
      "div",
      { class: "settings-tool-space-summary" },
      h("span", { class: "people-text" }, text),
      detail ? h("span", { class: "settings-tool-space-meta" }, detail) : null
    ),
    h("div", { class: "people-actions" }, buttons)
  );
}

function editableRow(text, { save, remove }) {
  const element = row(
    text,
    null,
    button("Edit", () =>
      element.replaceWith(editForm(text, "Change it to", { save, cancel: (form) => form.replaceWith(element) }))
    ),
    button("Delete", remove)
  );
  return element;
}

function editForm(value, label, { save, cancel }) {
  const input = h("input", { class: "settings-input", "aria-label": label, required: "required", maxlength: "280" });
  input.value = value;
  const form = h(
    "form",
    { class: "settings-tool-space-controls" },
    input,
    h("button", { type: "submit", class: "btn btn--primary" }, "Save"),
    button("Cancel", () => cancel(form))
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    save(input.value.trim());
  });
  requestAnimationFrame(() => input.focus());
  return form;
}

function addForm(label, add, hint) {
  const input = h("input", {
    class: "settings-input",
    "aria-label": label,
    placeholder: label,
    required: "required",
    maxlength: "280",
  });
  const form = h(
    "form",
    { class: "settings-form" },
    h(
      "div",
      { class: "settings-tool-space-controls" },
      input,
      h("button", { type: "submit", class: "btn btn--primary" }, "Add")
    ),
    hint ? h("p", { class: "settings-hint" }, hint) : null
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    add(input.value.trim());
  });
  return form;
}
