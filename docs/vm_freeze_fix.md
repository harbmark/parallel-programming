# VM freezes: cause, fix, and how to undo the fix later

## Cause (found 2026-11-29 on mark's laptop)

The Ubuntu VMs freeze for 20 s to several minutes ("soft lockups"). The guest
kernel log shows the host stopped running the VM's virtual CPUs, even while
they were idle:

```
watchdog: BUG: soft lockup - CPU#0 stuck for 69s! [swapper/0:0]
watchdog: BUG: soft lockup - CPU#1 stuck for 100s! [apport:2543]
rcu: INFO: rcu_preempt self-detected stall on CPU
```

(check with `sudo journalctl -k -b | grep -iE "soft lockup|rcu.*stall"`).
`swapper/0` is the idle task, so this is not caused by our program.

The VirtualBox log shows why (`%USERPROFILE%\VirtualBox VMs\<VM>\Logs\VBox.log`):

```
HM: HMR3Init: Attempting fall back to NEM: VT-x is not available
```

Windows' Hyper-V holds the CPU's virtualization feature (VT-x), so VirtualBox
runs the VM through Hyper-V ("NEM", "native API"), which stalls. Windows also
slows VirtualBox down when its window is in the background (for example while
the demo dashboard is shown in the browser).

Check on any laptop (PowerShell):

```
Select-String -Path "$env:USERPROFILE\VirtualBox VMs\<VM name>\Logs\VBox.log" -Pattern "execution engine|NEM:" | Select-Object -First 3
(Get-CimInstance Win32_ComputerSystem).HypervisorPresent
```

"fall back to NEM" or `True` means the laptop is affected.

## Apply the fix (each laptop, before the measurements / the demo)

1. Windows Security, Device security, Core isolation details: turn
   **Memory integrity** off.
2. Administrator PowerShell, one line at a time ("feature not found" is fine):

   ```
   bcdedit /set hypervisorlaunchtype off
   Disable-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform -NoRestart
   Disable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -NoRestart
   Disable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -NoRestart
   powercfg /powerthrottling disable /path "C:\Program Files\Oracle\VirtualBox\VirtualBoxVM.exe"
   ```

3. Restart Windows (Restart, not Shut down).
4. Check: `(Get-CimInstance Win32_ComputerSystem).HypervisorPresent` prints
   `False`, and a new VBox.log no longer contains "fall back to NEM". If
   VirtualBox now says VT-x is disabled, enable "Intel Virtualization
   Technology" in the BIOS.
5. Plug in the laptop and set the Windows power mode to Best performance.

While the fix is applied, WSL2, Docker Desktop and Windows Sandbox do not work.

### If the hypervisor is still present after the restart

On mark's laptop (2026-11-29) `HypervisorPresent` stayed `True` because the
laptop maker enabled virtualization-based security (VBS) with System Guard
Secure Launch (DeviceGuard `SecurityServicesRunning = {3, 4}`,
`EnableVirtualizationBasedSecurity = 1`, `Scenarios\SystemGuard\Enabled = 1`).
Credential Guard and Memory integrity were off.

Before changing them, check BitLocker (`manage-bde -status C:`). If protection
is on, have the recovery key ready (https://account.microsoft.com/devices/recoverykey)
or suspend it for one reboot: `manage-bde -protectors -disable C: -RebootCount 1`.

Administrator PowerShell:

```
reg add HKLM\SYSTEM\CurrentControlSet\Control\DeviceGuard /v EnableVirtualizationBasedSecurity /t REG_DWORD /d 0 /f
reg add HKLM\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\SystemGuard /v Enabled /t REG_DWORD /d 0 /f
bcdedit /set hypervisorlaunchtype off
```

Restart and check `HypervisorPresent` again. If still `True`, look in the
BIOS/UEFI for "Secure Launch", "DRTM" or "Intel TXT". Do not change the
`Scenarios\WindowsHello` key (it can break Windows Hello sign-in).

Simpler alternative: launch the demo from a laptop that is not affected
(check its VBox.log as above).

## Undo the fix later (after the course)

Administrator PowerShell, one line at a time:

```
bcdedit /set hypervisorlaunchtype auto
Enable-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform -NoRestart
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -NoRestart
powercfg /powerthrottling reset /path "C:\Program Files\Oracle\VirtualBox\VirtualBoxVM.exe"
```

Only if Hyper-V itself was enabled before (Windows Pro/Enterprise; check with
`Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All`
before applying the fix):

```
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -NoRestart
```

If VBS and Secure Launch were turned off (previous section), turn them back on:

```
reg add HKLM\SYSTEM\CurrentControlSet\Control\DeviceGuard /v EnableVirtualizationBasedSecurity /t REG_DWORD /d 1 /f
reg add HKLM\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\SystemGuard /v Enabled /t REG_DWORD /d 1 /f
```

(and re-enable any BIOS option you changed). Then turn **Memory integrity** back on
(only if it was on before; on mark's laptop it was already off) (Windows Security, Device security,
Core isolation details) and restart Windows. Check:
`(Get-CimInstance Win32_ComputerSystem).HypervisorPresent` prints `True`.

## Other cleanup after the course

- VirtualBox port forwarding for the demo dashboard (PowerShell):
  `& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" modifyvm "MPI" --natpf1 delete "dashboard"`
  (use `controlvm` instead of `modifyvm` while the VM is running).
- On mark's VM, the three lines added to `/etc/hosts` (matheos, heat-mark,
  heat-maroun): remove them with `sudo nano /etc/hosts`.
- Remove the VMs from the tailnet or delete the tailnet (project rules, section 11).

## Record per laptop

| Laptop | Affected (NEM)? | Fix applied | Undone after the course |
|---|---|---|---|
| Mark | yes (2026-11-29): VBS with System Guard Secure Launch keeps Hyper-V on (BitLocker on). `Microsoft-Hyper-V-All` not present (Windows Home); Memory integrity already off | Tried hypervisorlaunchtype off + features off; no effect because of VBS. Reverted the same day (hypervisorlaunchtype auto, VirtualMachinePlatform and HypervisorPlatform re-enabled, BitLocker suspended for one reboot). Decision: no security settings changed; launch the demo from an unaffected laptop | nothing left to undo (keep or reset the powercfg exception) |
| Matheos | | | |
| Maroun | | | |
