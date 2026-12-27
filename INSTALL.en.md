# Simon Installer · first alpha

[Русский](INSTALL.md) · [Back](README.en.md)

**For an ordinary retail Station, start with option 1.** Pick where Simon will hear you. The wizard, wake word, commands and local speech are in Russian.

| Option | Run the installer on | Audio path |
| --- | --- | --- |
| 1. Computer with an ordinary Station | A Linux PC | PC microphone and default output. Select the Station as a Bluetooth speaker if you like |
| 2. Computer with a prepared Lite 2 | A Linux PC | Lite 2 microphones and speaker over existing SSH. Keep the PC and Simon running |
| 3. Your own server with a prepared Lite 2 | Your Linux server | Same audio path. The server needs a private route to the Station. The PC can be switched off |

Linux x86-64 or ARM64 with glibc and Python 3.11+. Host checks ran on Debian 13 ARM64. Windows and macOS users can still try the [text demo](demo.py).

## Install

Extract the full archive into a new directory on the chosen host. In a terminal, open the directory containing `install.sh`. Run the wizard as an ordinary user. For a server, use the account that already has access to the speaker.

On Debian or Ubuntu, install the packages for your audio path.

**PC microphone**

```sh
sudo apt install python3 ca-certificates tzdata libatomic1 espeak-ng alsa-utils
```

**Prepared Lite 2 microphones**

```sh
sudo apt install python3 ca-certificates tzdata libatomic1 espeak-ng openssh-client gcc-arm-linux-gnueabihf libc6-dev-armhf-cross
```

For Bluetooth, pair your speaker first and choose it as the computer's output. Simon uses the default ALSA input and output. The Station's mute button **cannot mute the computer microphone**.

```sh
sh install.sh
```

The launcher checks the program manifest. Pick **1 then 1** for PC audio, **1 then 2** for a PC with Lite 2 audio or **2** for a server. For Station audio choose automatic identification or Lite 2 and enter an existing OpenSSH alias. There is no network scan. Enter a time zone and optionally your own OpenAI API key. Type `yes` to confirm installation. The wizard downloads a Russian Vosk model and library, checks SHA256 and tests local eSpeak NG synthesis. The voice differs from the one in the video.

On a computer, confirm again to start listening. Server mode enables a user service and waits for the first unblocked frame. If startup fails, the wizard attempts to remove its service and installation. It refuses to overwrite another service.

## Lite 2 requirements

Use an existing, authorized, noninteractive SSH key and previously verified host key. Use a private network between your server and the Station. Keep the Station's SSH port off the public internet. Server mode requires systemd user services and an SSH identity available without interactive prompts. Check `loginctl show-user "$USER" -p Linger`. Your user service manager must stay active after logout for unattended operation.

```sh
sh install.sh check
```

This read-only check covers board identity, firmware and basic audio availability. The only experimental profile is the **Lite 2 without a clock, YNDX-00028**. Board aliases are `yandex,prune-evt2` and `yandex,station-lite2`. Recognized firmware versions are `0.369.1.50.4794654278.20261021.133` and `0.372.1.21.4818286074.20261030.136`. Manual selection enforces the same checks.

If another program owns the microphones, use option 1. Simon Installer does not obtain root, stop Alice, change firmware, boot configuration, SSH settings, certificates or updates. Existing SSH access alone does not guarantee audio access.

Options 2 and 3 compile the [ARM audio client](device/simon_audio.c) on the host. Each session uploads it to a temporary directory on the Station and verifies its SHA256 and microphone switch. Normal exit removes the temporary copy. An abrupt failure may leave it in temporary storage. The Station's startup stays unchanged.

## Data, cost and voice checks

Get consent from people nearby. With Station audio, **continuous microphone audio**, including idle audio before the wake word, travels over SSH to the chosen host. With PC audio the microphone stays local. Simon does not write recordings or transcripts to disk. Vosk recognition and speech synthesis run on the host.

Without a key, try “Саймон, который час?” or “Саймон, кто ты?”. For conversation, opt into the paid OpenAI API during setup. After activation the recognized question and up to two previous exchanges go to `gpt-4o-mini`. API billing is separate from ChatGPT. Up to 100 attempts are allowed per process. Restarting resets this counter. There is no monetary cap here. Check provider costs first.

The host stores settings in `~/.local/share/simon-installer/private/`. The separate plaintext `key` file has mode 600. The host account and its administrator can access it. Never share the directory.

Say “Саймон”, wait for the cue and ask “Который час?”. Then try “Саймон, кто ты?” in one go. Say “стоп” during playback, check that “продолжай” gets no answer and call Simon again. After a complete answer you have five seconds for a follow-up. Test interruption and room noise yourself.

## Manage or remove

From the extracted folder, use `sh install.sh run` on the PC and Ctrl+C to stop. Use `sh install.sh status` to inspect the profile. On the server use `systemctl --user stop simon-core.service` and `systemctl --user start simon-core.service`.

Stop any foreground session before running `sh install.sh remove`. On confirmation, this deletes the installation directory including the local key. Keep unrelated files elsewhere. Removing the local copy does not revoke the key at the provider. To switch keys or profiles, remove and reinstall.

**Validation scope.** Clean Linux install, asset downloads, synthetic speech recognition, speech synthesis, ARM compilation, service file verification, a simulated speaker session and removal. This alpha has not been verified on a physical Station. The setup in the video was a different build.
