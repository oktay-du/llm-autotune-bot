# Windows x64 setup package

Use Python 3.14 and the app's pinned build dependencies. Run from a Windows x64
checkout with the version in the app and in `scripts/sharedsetup-profile.json`
aligned.

```powershell
python scripts/Build-WindowsPackage.py --dependencies C:/stage/deps --output C:/stage/output
python scripts/Build-WindowsPackage.py --check C:/stage/output/build.lock.json
```

The build pins the public SharedSetup v2 ZIP and Windows executable by SHA-256.
Keep the previous output and supply its regular app lock with `--previous-lock`
when rebuilding. An unchanged version requires an identical payload. A later
stable engine reported by `--check` needs review and new pins before repackaging.
Review both the app and previous locks before approving a release.

The default inventory and its approved SHA-256 cover one known signed historical
layout. To add a reviewed layout, generate an inventory with the pinned engine
and `--inventory PRIOR_PROFILE VERIFIED_INSTALLED_LAYOUT OUTPUT_JSON`. Verify
the signed original before reconstructing managed program files and bundled
runtimes. Supply the reviewed inventory or array with `--baseline` and
`--baseline-sha256`. Keep settings and external data out of references.

Keep the regular app ID. Install from an EXE outside the app folder. Use a
read-only update plan before adopting an older unregistered layout. Desktop and
Start menu shortcuts can be enabled or disabled together with `--links` and
`--no-links`, or individually with `--desktop`, `--menu`, `--no-desktop` and
`--no-menu`. PATH uses `--path` and `--no-path`. Omitted options retain the
registered values. The package uses the app version once in its filename.

The v2 package footer must remain intact. Qualify detached publisher verification
and the existing in-app updater before any public release.
