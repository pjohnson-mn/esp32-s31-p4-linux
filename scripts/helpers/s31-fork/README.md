# Preserve the tested S31 Wi-Fi workaround

Run in WSL on the Linux filesystem. Keep this extracted folder outside the repository. The example assumes it is at ~/s31-fork. Keep the current checkout at the revision used for the working build. Record any separate local changes before proceeding.

## Create your branch

Create your own fork at https://github.com/GrieferPig/esp32-s31-p4-linux/fork and keep the original repository name. Leave your existing origin untouched. Replace YOUR_GITHUB_NAME in the remote URL with your GitHub login. Use SSH if you already authenticate that way. Verify your identity with git config user.email before publishing to a public fork.

```bash
cd ~/dev/esp32/s31/esp32-s31-p4-linux
git status --short
git remote -v
git rev-parse HEAD
git submodule status buildroot
git switch -c s31-wifi-workaround
git remote add myfork https://github.com/YOUR_GITHUB_NAME/esp32-s31-p4-linux.git
python3 ~/s31-fork/install.py
```

The preview checks the pinned S31 config and reverses and reapplies the three patches on a temporary copy of your already modified driver. It checks for a byte-identical round trip. Other local edits outside the patched sections would need separate review. A fresh build is the test of reproducibility.

## Install and review

After a successful preview, run the following. The helper modifies only the S31 defconfig and creates three numbered patch files. Do not reapply the patches manually to the working kernel tree.

```bash
python3 ~/s31-fork/install.py --write
git diff -- buildroot-external/configs/esp32s31_defconfig
git add -- buildroot-external/configs/esp32s31_defconfig
git add -f -- buildroot-external/board/esp32-s31/wifi-patches/linux/8b172cef95d42f954ff96d1ad4db2aeb6420fad8/000[123]-s31-*.patch
git diff --cached --stat
git diff --cached
```

Expect exactly four staged files. Check the changes for accidental local settings. Keep binaries, logs, captures, network credentials and unrelated edits out of this commit. If the branch includes private local commits, review the whole branch before pushing.

```bash
git commit -m "esp32s31: apply experimental Wi-Fi TX workarounds to the pinned kernel"
```

The new directory is appended to BR2_GLOBAL_PATCH_DIR. Buildroot applies the patches in numerical order for this kernel revision. A kernel version change requires reviewing and porting the patches. The helper is only for importing them once. The fork itself contains everything needed for subsequent builds.

## Verify from the committed files

This optional check uses an independent local clone of the committed branch so untracked files cannot influence the result. It needs disk space and time for a full build. Choose a new path if the destination exists. Keep the Windows paths containing spaces out of PATH for the build.

```bash
(
  set -e
  export PATH="$(printf '%s\n' "$PATH" | tr ':' '\n' | grep -v '[[:space:]]' | paste -sd: -)"
  base="$PWD"
  git clone --no-local --branch s31-wifi-workaround "$base" ../s31-verify
  cd ../s31-verify
  git submodule update --init buildroot
  make TARGET=esp32s31 BR2_DL_DIR="$base/cache/downloads/buildroot" image
  grep -F sm_data_6m_submitted out-buildroot-esp32s31/build/linux-8b172cef95d42f954ff96d1ad4db2aeb6420fad8/drivers/net/wireless/espressif/esp32s31_softmac.c
)
```

If a relative submodule URL fails to resolve from the local clone, initialize the submodule from its official HTTPS URL in .gitmodules. Confirm the Waveshare image and test on a spare compatible board before making a reproducibility claim.

## Publish when ready

From the original checkout, verify that myfork is your own account. Review the outgoing commits and run a dry run first.

```bash
git remote get-url --push myfork
git log --oneline origin/main..HEAD
git push --dry-run myfork HEAD:refs/heads/s31-wifi-workaround
git push -u myfork s31-wifi-workaround
```

Posting an issue is separate. Check existing issues before submitting a report with the build commit and branch link. For a kernel PR, use the repository and branch requested by the maintainer. Keep the working branch intact. For an additional test, compare data_6m=Y and N on the same association, using a serial console to restore Y. Use the same reachable external host and record packet loss and changes in retry counters.
