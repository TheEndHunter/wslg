# PulseAudio 17.0 fixes

Keep the WSLg RDP sink and source from Microsoft's working branch.
The six numbered patches come from [Azure Linux 4's PulseAudio package](https://github.com/microsoft/azurelinux/tree/f9c1fef5ff8cdc9fbdb0e4b904514b20508b35c4/specs/p/pulseaudio).
They cover ALSA UCM, Bluetooth logging, volume tests, RTP byte order and stream timing.
The distro's desktop autostart and autospawn policies are omitted.

Apply these in numeric order to a clean vendor tree. The Docker build uses
`git apply` in the audio stage and stops if any patch fails. It leaves the
host checkout unchanged. When refreshing the pin, check which fixes have
already landed, remove those patches, and verify the RDP modules again.
