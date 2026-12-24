# Build the installer and hand the program to the clinic

## 1. Build (on your PC)
1. Run `installer\build_installer.bat`. It uses `installer/eyeclinic.spec` and then Inno Setup (`installer/eyeclinic.iss`).

## 2. Test on a clean PC (no Python, no PyCharm) before the clinic
Tick each one. If one fails, send the file made by "Send Feedback" and a photo of the error.

- [ ] Installer runs, program starts, login works (database on the clinic server PC is reachable).
- [ ] Patients: add one, search it, archive and restore it.
- [ ] Print a patient label and an invoice PDF (Arabic text must be joined and right-to-left).
- [ ] WhatsApp Reminders: Open WhatsApp opens the chat with the message.
- [ ] Lock screen: Ctrl+L, wrong password, right password.
- [ ] Import Old System (administrator): Preview, check the numbers, Import.
- [ ] Send Feedback creates a zip on the Desktop.

## 3. Two or more PCs on the same network
- [ ] PC1 checks a patient in the waiting room: PC2 shows it within a few seconds.
- [ ] PC1 takes a payment: PC2's drawer total changes.
- [ ] Switch the server PC off: the other PCs show a clear message, no crash.

## 4. Backup and restore (do this once on a COPY, never on the live data first)
1. Make a backup from the program (Backups).
2. Create an empty test database, restore the backup into it.
3. Compare: number of patients, invoices and the total of payments must be the same.
4. Do this again after every program update that changes the database.

## 5. What to tell the clinic
- Keep the Desktop zip files from "Send Feedback" and send them with a short description.
- Do not type passwords into messages or screenshots.
- The old program stays untouched until the new one has run a full normal day.
