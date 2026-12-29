# Press one thread in the Claude app's own list, so "Open in Claude" lands on that exact thread (several can share a name; the app takes no link to one).
# It looks for the link that carries the thread's id. The list not on screen = the project is pressed first. Nothing found = the app stays where it was.
param([string]$Project, [string]$Thread)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [Windows.Automation.AutomationElement]
$isLink = New-Object Windows.Automation.PropertyCondition($A::ControlTypeProperty, [Windows.Automation.ControlType]::Hyperlink)
function Press($end) {
    foreach ($p in Get-Process claude -ErrorAction SilentlyContinue | Where-Object MainWindowTitle) {
        foreach ($e in $A::FromHandle($p.MainWindowHandle).FindAll('Descendants', $isLink)) {
            $v = $null; $i = $null
            if ($e.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$v) -and $v.Current.Value.EndsWith($end) -and
                $e.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern, [ref]$i)) { $i.Invoke(); return $true }
        }
    }
    return $false
}
$asked = $false
foreach ($n in 1..12) {
    if (Press "?thread=$Thread") { 'opened'; exit }
    if (-not $asked -and $n -gt 2) { $asked = Press "/project/$Project" }
    Start-Sleep -Milliseconds 500
}
'not in the list'
