# Amazing Chat in both stores

Amazing Chat is distributed by Amazing AI Tools as a signed Flatpak for AMD64 (`x86_64`) and ARM64 (`aarch64`). Bravion uses that existing package, application ID `tools.amazingai.Chat`, on its `stable` branch. The hosted service and accounts remain with the publisher.

The integration applies to newly built desktop images containing these changes. Previously published images do not acquire the new Bravion Store card automatically. No Flathub submission or separate Amazing Chat package is needed.

## Bravion Store

Open Bravion Store, search for **Amazing Chat**, and choose **Install**. It adds the bundled, signed repository descriptors and installs the native architecture for your account, including the runtime supplied by Flathub. It does not require sudo.

Choose **Open** to launch it through Flatpak. A matching stable installation made in COSMIC Store is recognized when Bravion Store opens, including an installation for all users. A user installation takes priority. Bravion does not create a second launcher, copy the application into your home directory, or override browser and sign-in protocol associations.

After installation, **Verify** checks that Flatpak still has the application. Use COSMIC Store's Updates page to update it. If another store installs or removes the app while Bravion Store is open, reopen Bravion Store to refresh its status. Failed installations retain a per-user installation log and can be retried.

## COSMIC Store

The image configures the `amazing-chat` software source for the system and adds it for each desktop user at login. Its AppStream metadata is refreshed when online, allowing COSMIC Store to find Amazing Chat by name. If login occurred offline, open COSMIC Store after connecting and refresh its catalog.

Install or update Amazing Chat there as you would another Flatpak application. Both stores use the publisher's repository and the same application ID. Existing software sources are preserved; Bravion Store reports a conflicting `amazing-chat` source URL instead of installing from it.

## Existing images and other COSMIC desktops

Run these commands as your desktop user:

```sh
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user https://api.chat.app.amazing-ai.tools/downloads/desktop/linux/AmazingChat.flatpakref
```

Review Flatpak's permissions prompt and confirm installation. The reference includes the publisher's signing key and repository URL. Flatpak chooses the native architecture and configures an update source. Open COSMIC Store again to refresh its installed-app view, or launch directly:

```sh
flatpak run tools.amazingai.Chat
```

This installs the application on existing desktops; it does not upgrade the older Bravion Store binary. That card requires an image or Store build containing this integration. To expose the full publisher catalog without installing the application, add the bundled descriptor from this source checkout:

```sh
flatpak remote-add --user --if-not-exists amazing-chat rootfs/usr/share/bravion/flatpak/amazing-chat.flatpakrepo
flatpak update --user --appstream amazing-chat
```

The descriptor's public signing-key fingerprint is `0B8D A9CB 129E 95B1 767C 50FB BB51 E53E 02E8 9FF4`. It was obtained from the publisher's HTTPS Flatpak reference. GPG verification remains enabled. The Bravion Store icon is the unchanged official 512-pixel icon exported by the AMD64 package at commit `c1456d37d8913eb10d23defa437d9b2cf4b2aadbf4d83212fdaad8b20177d81b`.

## Validation scope

Store regression tests cover native stable refs, user/system installation discovery and launch selection, installation failure and retry, and conflicting source names. Repository-wide source checks also run before promotion. Package downloads and graphical checks are recorded separately from these source tests; installing ARM64 on an AMD64 test host does not establish native ARM64 graphical operation. Account sign-in requires the user's own credentials and is not supplied by Bravion.

On 18 December 2026, validation of this integration passed:

- All 20 Rust Store tests, 162 repository tests, two browser-launcher tests, standalone Rust checks, and the image-growth self-test.
- Signed installation of the official AMD64 and ARM64 Flatpaks in an isolated user installation, with the expected GNOME 50 runtimes. Both architectures have application and AppStream refs in their repository summaries; native-host Flatpak search found Amazing Chat.
- A fresh AMD64 installation through the compiled Bravion Store installer, with the bundled repository descriptors. The installed commit matched the official package.
- The desktop-user repository setup script and the resulting Flatpak catalog search, plus opening the installed client through Bravion Store's **Open** button.
- Rendering of the compiled Bravion Store and the AMD64 client in a virtual display, and rendering of the client on a headless Weston Wayland compositor with X11 sockets disabled.

These checks do not establish account sign-in, a full COSMIC graphical session, native ARM64 graphics, or a newly built and published Bravion image containing the integration. Those results must be recorded separately when tested.
