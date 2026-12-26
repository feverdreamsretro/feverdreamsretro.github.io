# FDR Bridge · Android prototype 0.1.0

The application monitors a user-selected Snapseed export directory through the Storage Access Framework. It stages byte-identical originals privately on the device, detects duplicates by SHA-256, and provides approve/archive actions in notifications and in-app. New files only by default; importing older files is an explicit action. WorkManager checks periodically (minimum 15 minutes, Android may delay) and on opening the app.

## Build
Run the FDR Bridge - Build Android workflow. Download the APK artifact. This is a debug prototype signed with a build-specific key, not a Play Store release.

## Google Drive
Before direct Drive sync is available, enable Drive API in your Google Cloud project and register an Android OAuth client with package `retro.fdr.bridge` and SHA-1 of the actual installed APK certificate (provided in the build artifact). Configure the OAuth consent screen and your own Google account as test user, if applicable. The app requests the Drive scope to access existing folders; no passwords, private keys or tokens are bundled. A stable private signing key is needed before distributing future upgrades.

Select the exact Snapseed folder, allow notifications, enter the Google account in the app, and consent. The app checks the authenticated account and requires exactly one writable folder with each of the existing names in My Drive root: FDR_Master Archive, FDR_To_Publish, FDR_Posted. It does not create or rename these folders. Every eligible edit is backed up; only approved originals are copied into the publication queue. The existing GitHub scheduled importer publishes them. The app checks the deployed site's data by the existing deterministic ID before moving its own queue copy to Posted. Manual queue files are never removed by the app. No Instagram login or claim of Instagram publication verification.

## Prototype limits
End-to-end permission, notifications, background scanning, and Drive operations must be tested on a real Android device. No deletion of local original or archive. Android may delay background jobs. A photo approved before the actual Instagram post may reach the site first. Similarity review in the existing server importer still applies. Local staging retains originals for retry.


## Duplicate review (0.1.3)
The Duplicates section refreshes the latest importer report and the open daily-audit issues. The importer encrypts the list of matching archive IDs separately for each suspect using the SHA-256 of that exact original as key material. The public repository report contains no Drive file names or IDs, no raw checksums, and no private photos. The app obtains the matching original from the authenticated queue and decodes the report locally. This protects the mapping from readers who do not already know the exact original bytes/checksum. The deployed site supplies the published comparison thumbnails.

Confirm duplicate moves that particular Drive queue file to the existing Master Archive folder, retaining the original and updating the local approval (if present). Keep both writes a Drive file property binding approval to the exact bytes and complete set of reviewed reference IDs. The importer rechecks the token; changed matches or changed bytes require new review. The read-only service account retains its existing access. No photos are deleted. Review results for already-published photos can be dismissed on the device or opened in GitHub for follow-up; no automatic removal from the site.

A scheduled import refreshes the report, so newly queued photos may not yet have review results, and references awaiting site deployment must be refreshed later. Review controls require a verified current Drive file and report. This version uses the existing release signing key and database schema. Install in place over 0.1.2; validate Drive operations on a real device.


## Undo publication approval (0.1.4)
Queue items have a Retirar da fila button. Cancellation is stored immediately, preventing local requeue; the worker preserves a checksum-verified master copy and marks then trashes only matching queue files. The importer checks the withdrawal property and queue membership before importing. The original and any already published image are preserved. If a publish cycle has already progressed past its queue check, the app may report that the photo was published first. The app also reconciles the repository's explicit withdrawn ID list. A failed cloud action remains pending for retry. No database migration or signing-key change.


## Local queue cleanup (0.1.5)
Queue cards include Limpar só no app, which records a terminal local dismissal (decision 5) without modifying any file, remote metadata, or website. The record remains visible in Archive, with its original hash and remote IDs retained. Both the local scanner and background sync skip dismissed records. Limpar publicadas do app verifies exact IDs against the deployed site via a GET request and applies the same local dismissal only to matching queue records. No database migration is needed. Local cleanup does not cancel a real Drive queue entry.


## Published photo management (0.1.6)
The Posted tab includes Gerenciar fotos publicadas, which opens the existing HTTPS administration page in an external browser. Authentication and withdrawal remain on the site; the app neither stores a GitHub token nor performs a deletion. No sync, storage, schema, or signing-key changes.
