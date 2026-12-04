param([ValidateSet('Install','Start','Stop','Remove','Status')][string]$Action = 'Status')
$ErrorActionPreference = 'Stop'
$taskName = "PhonePhotoDrop-$env:USERNAME"
$runnerPath = Join-Path $PSScriptRoot 'background_runner.py'
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($task -and $task.Actions.Arguments -notcontains ('"' + $runnerPath + '"')) {
    throw 'A task with this name belongs to another project. No changes made.'
}
switch ($Action) {
    'Install' {
        if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Install the project dependencies first.' }
        $taskAction = New-ScheduledTaskAction -Execute $pythonPath -Argument ('"' + $runnerPath + '"') -WorkingDirectory $PSScriptRoot
        $account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
        $principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
        Register-ScheduledTask -TaskName $taskName -Action $taskAction -Trigger $trigger -Principal $principal -Settings $settings -Description 'Receive phone photos after user logon; opens photos on the user desktop.' -Force | Out-Null
    }
    'Start' { Start-ScheduledTask -TaskName $taskName }
    'Stop' { Stop-ScheduledTask -TaskName $taskName }
    'Remove' {
        if ($task) { Stop-ScheduledTask -TaskName $taskName; Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
    }
    'Status' { Get-ScheduledTask -TaskName $taskName | Select-Object TaskName,State; Get-ScheduledTaskInfo -TaskName $taskName | Select-Object LastRunTime,LastTaskResult }
}
