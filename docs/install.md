# Installation and recovery

## Start with the sample

Download **CyberShell-Release.zip** from the [v0.2.2-beta release](https://github.com/NeilBhandari/CyberShell/releases/tag/v0.2.2-beta). Compare the SHA-256 digest against the attached checksum using `Get-FileHash .\CyberShell-Release.zip -Algorithm SHA256` in PowerShell or `shasum -a 256 CyberShell-Release.zip` in a terminal.

Unpack the entire project into a writable folder. Use Python 3.12–3.14. From a clone or GitHub source archive, install Node.js 24 with npm as well. A prepared release already contains the web build.

1. From the project folder, run `python start.py --setup-only`. On Windows with multiple Python versions, select one with `py -3.12 start.py --setup-only`. Substitute `python3` for `python` on Linux or macOS.
2. Run `python start.py --check`. Look for three **Completed** rows and zero calls. The check covers the bundled apps and local controls. It does not validate external providers, GitHub access or Docker.
3. Run `python start.py --open`. In **Help & guide**, browse orbit-api. Reopen the guide and choose **Inspect a finding** or **View the Quick audit**. **Download the report** exports the latest completed Quick audit of orbit-api.
4. Use **Run Quick again** to open the configuration. Check the repository and mode before clicking **Start audit**. The sidebar and the default **Findings** view count open issues in each repository’s latest eligible audit. **Full history** includes earlier results.
5. For a second demo, open **Benchmarks** and select ledger. Compare the recorded approaches, expand the ground truth, then use **Run benchmark → Quick** to run a local comparison against the original files. Agent modes require a separate confirmation and can consume usage.

For your own projects, [connect a model](guide.md#connect-a-model) or stay with Quick. Optional Docker checks have [separate setup instructions](checks.md#optional-runners).

## If something goes wrong

| Symptom | What to do |
| --- | --- |
| Python or npm is missing | Check `python --version`, `node --version` and `npm --version` in a fresh terminal. A prepared ZIP needs only Python unless the web files change. |
| Installation stopped or a package went missing | Check your connection. Run `python start.py --refresh --setup-only`, then `python start.py --check`. For a broken virtual environment, stop the server and rename `.venv` before repeating setup. |
| The launcher wants Node after an update | It compares the web sources and the compiled files with the build manifest. Re-extract a complete prepared ZIP or install Node.js and rebuild with `python start.py --setup-only`. |
| Port already in use | Check the original terminal. If another program owns the port, try `python start.py --port 8720 --open`. |
| Cannot lock workspace | Use the existing server or stop it before restarting. Check folder permissions. A leftover lock file is normal. Deleting it during a run can break the lock. |
| Server offline | Restart the server using the same database and port. Click **Retry connection**. Check the audit status before repeating any action whose response was lost. |
| Local write interrupted | Open **Repositories → Recover local files**. If CyberShell names a file beside the original, move that file to a safe folder and compare the two versions before retrying. Keep the workspace database until recovery finishes. |
| Settings changed in another tab | Copy the changes you still want to make. Choose **Reload saved settings**, check the saved call limit and reapply your changes. |
| Audit interrupted | After an unexpected exit, open the paused audit and review the budget before resuming. A request in flight may have consumed usage. An intentional shutdown requests cancellation of active work. |

## Upgrade

Version 0.2.2-beta records checkpoints for new audits. You can still inspect the final task list and findings from older audits. Start a new audit to use **Replay**.

If you’re coming from a version earlier than 0.2.1-beta, run a full Quick audit of local projects to pick up the updated checks and file filters. Save any pending patches before reimporting older GitHub snapshots.

Stop the server first. Back up the private `.cybershell` folder securely, including the database and rollback records. If you set `CYBERSHELL_DB`, back up that database separately. Keep the backup out of Git. Saved credentials may depend on your OS account. Reconnect providers in Settings if needed.

For a Git checkout, update the source and rerun the launcher. For a ZIP, extract to a new folder. With the server stopped, transfer the original `.cybershell` folder to the new project before first launch. Leave the old virtual environment behind. Verify that your history is present and local project paths still resolve before applying changes.

## Build the prepared ZIP

From a trusted Git checkout with Python, Node.js and npm, commit the intended files locally. Run `python release.py ../CyberShell-Release.zip`. The builder reads **HEAD**, installs web dependencies in a temporary folder and adds the built assets and their manifest. Uncommitted edits are excluded. Review the tracked files before sharing. The build does not publish anything.

Extract to a clean directory, repeat the setup and offline check, then run the sample workflow. The manifest catches stale or missing files. It is not a signature. Only install code from a source you trust.
