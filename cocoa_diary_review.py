"""Native report-order table for reviewing diary inserts."""

# SPDX-License-Identifier: GPL-3.0-or-later

from uuid import uuid4

import objc
from AppKit import (
    NSAlert, NSAlertFirstButtonReturn, NSButton, NSDragOperationMove, NSDragOperationNone,
    NSEventModifierFlagCommand, NSFont, NSLineBreakByTruncatingTail, NSMakeRect, NSPasteboard, NSPopUpButton,
    NSScrollView, NSTableColumn, NSTableView, NSTableViewDropOn, NSTextField, NSView,
)
from Foundation import NSMutableIndexSet, NSObject


_DRAG = "org.mycamino.diary-review.rows"


class DiaryReviewTable(NSTableView):
    @objc.IBAction
    def cut_(self, sender):
        self.review.cut_(sender)

    @objc.IBAction
    def paste_(self, sender):
        self.review.paste_(sender)

    def keyDown_(self, event):
        key = str(event.charactersIgnoringModifiers() or "").lower()
        if event.modifierFlags() & NSEventModifierFlagCommand and key in {"x", "v"}:
            if key == "x":
                self.cut_(None)
            else:
                self.paste_(None)
            return
        objc.super(DiaryReviewTable, self).keyDown_(event)


class DiaryReviewController(NSObject):
    @objc.python_method
    def configure(self, model, table, status):
        self.model = model
        self.table = table
        self.status = status
        self.cut_token = None
        self.cut_rows = ()
        self.drag_token = str(uuid4())
        self.drag_rows = ()
        self.refresh()

    @objc.python_method
    def refresh(self, selected=()):
        from report_diary_review import REVIEW

        self.rows = self.model.rows()
        self.table.reloadData()
        if (button := getattr(self, "review_jump", None)) is not None:
            count = sum(row.slot == REVIEW and row.uid is not None for row in self.rows)
            button.setTitle_(self.model.text(f"Review assignments ({count})", f"Zuordnung prüfen ({count})"))
            button.setEnabled_(bool(count))
        if selected:
            indexes = NSMutableIndexSet.indexSet()
            for i, row in enumerate(self.rows):
                if row.uid in selected:
                    indexes.addIndex_(i)
            self.table.selectRowIndexes_byExtendingSelection_(indexes, False)
            if indexes.count():
                self.table.scrollRowToVisible_(indexes.firstIndex())

    @objc.python_method
    def selected_rows(self, indexes):
        if not indexes.count():
            return ()
        return tuple(self.rows[i].uid for i in range(indexes.firstIndex(), indexes.lastIndex() + 1)
                     if indexes.containsIndex_(i))

    def numberOfRowsInTableView_(self, _table):
        return len(self.rows)

    def tableView_viewForTableColumn_row_(self, _table, column, index):
        row = self.rows[index]
        key = str(column.identifier())
        title = row.title if row.heading else "    " + row.title
        value = {"title": title, "date": row.track_date, "detail": row.detail}[key]
        view = NSTextField.labelWithString_(value)
        view.setLineBreakMode_(NSLineBreakByTruncatingTail)
        view.setToolTip_(value.strip())
        if row.heading:
            view.setFont_(NSFont.boldSystemFontOfSize_(13))
        return view

    def tableView_writeRowsWithIndexes_toPasteboard_(self, _table, indexes, pasteboard):
        rows = self.selected_rows(indexes)
        if not self.model.editable(rows):
            return False
        self.drag_rows = rows
        pasteboard.declareTypes_owner_([_DRAG], None)
        return pasteboard.setString_forType_(self.drag_token, _DRAG)

    def tableView_validateDrop_proposedRow_proposedDropOperation_(self, table, info, row, operation):
        if info.draggingSource() != table or info.draggingPasteboard().stringForType_(_DRAG) != self.drag_token:
            return NSDragOperationNone
        on = operation == NSTableViewDropOn
        slot, before = self.model.boundary(row, on=on)
        return NSDragOperationMove if slot is not None and before not in self.drag_rows else NSDragOperationNone

    def tableView_acceptDrop_row_dropOperation_(self, table, info, row, operation):
        if self.tableView_validateDrop_proposedRow_proposedDropOperation_(table, info, row, operation) == NSDragOperationNone:
            return False
        if not self.model.drop(self.drag_rows, row, on=operation == NSTableViewDropOn):
            return False
        self.refresh(self.drag_rows)
        return True

    @objc.IBAction
    def cut_(self, _sender):
        rows = self.selected_rows(self.table.selectedRowIndexes())
        if self.model.editable(rows):
            self.cut_rows, self.cut_token = rows, str(uuid4())
            clipboard = NSPasteboard.generalPasteboard()
            clipboard.declareTypes_owner_([_DRAG], None)
            clipboard.setString_forType_(self.cut_token, _DRAG)
            self.status.setStringValue_(self.model.text("Select the destination, then Paste.", "Ziel auswählen, dann einfügen."))

    @objc.IBAction
    def paste_(self, _sender):
        row = self.table.selectedRow()
        if (row >= 0 and self.cut_token and NSPasteboard.generalPasteboard().stringForType_(_DRAG) == self.cut_token
                and self.model.paste_on(self.cut_rows, row)):
            self.refresh(self.cut_rows)
            self.cut_rows, self.cut_token = (), None
            self.status.setStringValue_("")

    @objc.IBAction
    def skip_(self, _sender):
        from report_diary_review import SKIP

        rows = self.selected_rows(self.table.selectedRowIndexes())
        if self.model.move(rows, SKIP):
            self.refresh(rows)

    @objc.IBAction
    def choose_(self, _sender):
        rows = self.selected_rows(self.table.selectedRowIndexes())
        if len(rows) != 1 or not (slots := self.model.candidate_slots(rows[0])):
            self.status.setStringValue_(self.model.text("Select a row with available candidates.",
                                                        "Eine Zeile mit verfügbaren Zielen auswählen."))
            return
        alert = NSAlert.alloc().init()
        alert.setMessageText_(self.model.text("Choose a track", "Track auswählen"))
        alert.setInformativeText_(self.model.matches[rows[0]].section.display_title)
        alert.addButtonWithTitle_(self.model.text("Assign", "Zuordnen"))
        alert.addButtonWithTitle_(self.model.text("Cancel", "Abbrechen")).setKeyEquivalent_("\N{ESCAPE}")
        popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0, 0, 525, 26), False)
        for i, (label, _) in enumerate(slots, 1):
            popup.addItemWithTitle_(f"{i}. {label}")
        alert.setAccessoryView_(popup)
        if alert.runModal() == NSAlertFirstButtonReturn and popup.indexOfSelectedItem() >= 0:
            if self.model.move(rows, slots[popup.indexOfSelectedItem()][1]):
                self.status.setStringValue_("")
                self.refresh(rows)

    @objc.IBAction
    def toggle_(self, sender):
        self.model.enable_replacement(bool(sender.state()))
        self.refresh()

    @objc.IBAction
    def nextReview_(self, _sender):
        from report_diary_review import REVIEW

        current = self.table.selectedRow()
        pending = [i for i, row in enumerate(self.rows) if row.slot == REVIEW and row.uid is not None]
        if pending:
            index = next((i for i in pending if i > current), pending[0])
            self.table.selectRowIndexes_byExtendingSelection_(NSMutableIndexSet.indexSetWithIndex_(index), False)
            self.table.scrollRowToVisible_(index)
            self.table.window().makeFirstResponder_(self.table)


def review_diary_table(diary, model):
    text = model.text
    alert = NSAlert.alloc().init()
    alert.setMessageText_(text("Review Diary Chapters", "Tagebuchkapitel prüfen"))
    alert.setInformativeText_(text(
        "Report headings are bold. Drop a diary row on a chapter to add it there, or between rows to change its position. You can also cut and paste.",
        "Berichtsüberschriften sind fett. Eine Tagebuchzeile auf ein Kapitel oder zwischen Zeilen ziehen. Ausschneiden und Einfügen geht ebenfalls.")
        + ("\n" + " ".join(diary.warnings) if diary.warnings else ""))
    alert.addButtonWithTitle_(text("Apply", "Übernehmen"))
    alert.addButtonWithTitle_(text("Cancel", "Abbrechen")).setKeyEquivalent_("\N{ESCAPE}")
    wrapper = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 755, 388 if model.imported else 359))
    scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 38, 755, 293))
    scroll.setHasVerticalScroller_(True)
    scroll.setAutohidesScrollers_(True)
    table = DiaryReviewTable.alloc().initWithFrame_(scroll.bounds())
    table.setRowHeight_(22)
    table.setUsesAlternatingRowBackgroundColors_(True)
    table.setAllowsMultipleSelection_(True)
    table.registerForDraggedTypes_([_DRAG])
    table.setDraggingSourceOperationMask_forLocal_(NSDragOperationMove, True)
    for key, title, width in (("title", text("Report order", "Reihenfolge im Bericht"), 426),
                              ("date", text("Date", "Datum"), 106),
                              ("detail", text("Type / Status", "Typ / Status"), 204)):
        col = NSTableColumn.alloc().initWithIdentifier_(key)
        col.setTitle_(title)
        col.setWidth_(width)
        table.addTableColumn_(col)
    scroll.setDocumentView_(table)
    wrapper.addSubview_(scroll)
    status = NSTextField.labelWithString_("")
    status.setFrame_(NSMakeRect(447, 7, 308, 20))
    status.setLineBreakMode_(NSLineBreakByTruncatingTail)
    wrapper.addSubview_(status)
    controller = DiaryReviewController.alloc().init()
    controller.configure(model, table, status)
    table.review = controller
    table.setDataSource_(controller)
    table.setDelegate_(controller)
    table.reloadData()
    for i, (title, action) in enumerate(((text("Cut", "Ausschneiden"), "cut:"),
                                          (text("Paste", "Einfügen"), "paste:"),
                                          (text("Skip", "Auslassen"), "skip:"),
                                          (text("Choose Track...", "Track wählen ..."), "choose:"))):
        button = NSButton.buttonWithTitle_target_action_(title, controller, action)
        button.setFrame_(NSMakeRect(i * 106, 2, 125 if i == 3 else 102, 30))
        button.setToolTip_((
            text("Cut selected diary rows for moving them to another chapter.",
                 "Ausgewählte Tagebuchzeilen zum Verschieben ausschneiden."),
            text("Move the cut rows to the selected destination.", "Ausgeschnittene Zeilen am gewählten Ziel einfügen."),
            text("Leave the selected diary rows out of this export.", "Ausgewählte Tagebuchzeilen nicht exportieren."),
            text("Choose among matching tracks for the selected diary row.",
                 "Für die ausgewählte Tagebuchzeile einen der passenden Tracks wählen."),
        )[i])
        wrapper.addSubview_(button)
    if model.imported:
        checkbox = NSButton.checkboxWithTitle_target_action_(
            text("Replace already inserted diary sections", "Bereits eingefügte Tagebuchabschnitte ersetzen"), controller, "toggle:")
        checkbox.setFrame_(NSMakeRect(0, 361, 755, 24))
        checkbox.setToolTip_(text("Make previously imported entries editable in the new copy. Existing edits can be replaced.",
                                  "Bereits übernommene Einträge in der neuen Kopie bearbeiten. Eigene Textänderungen können ersetzt werden."))
        wrapper.addSubview_(checkbox)
    jump = NSButton.buttonWithTitle_target_action_("", controller, "nextReview:")
    jump.setFrame_(NSMakeRect(0, 331, 227, 26))
    jump.setToolTip_(text("Jump to the next diary entry with an unresolved assignment.",
                          "Zum nächsten Tagebucheintrag mit ungeklärter Zuordnung springen."))
    wrapper.addSubview_(jump)
    controller.review_jump = jump
    controller.refresh()
    alert.setAccessoryView_(wrapper)
    try:
        while alert.runModal() == NSAlertFirstButtonReturn:
            assignments = model.export()
            if any(section.uid in model.imported for sections in assignments.values() for section in sections):
                confirm = NSAlert.alloc().init()
                confirm.setMessageText_(text("Replace selected diary sections?", "Ausgewählte Tagebuchabschnitte ersetzen?"))
                confirm.setInformativeText_(text("Manual edits in those sections will be replaced in the new copy.",
                                                 "Manuelle Änderungen in diesen Abschnitten werden in der neuen Kopie ersetzt."))
                confirm.addButtonWithTitle_(text("Replace in Copy", "In Kopie ersetzen"))
                confirm.addButtonWithTitle_(text("Review Again", "Weiter prüfen"))
                if confirm.runModal() != NSAlertFirstButtonReturn:
                    continue
            return assignments, model.export_dates()
        return None
    finally:
        table.setDelegate_(None)
        table.setDataSource_(None)
        table.review = None
        controller.table = None
