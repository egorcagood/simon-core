using System.Windows;
namespace Studio;
public partial class App : Application
{
    Mutex? one;
    protected override void OnStartup(StartupEventArgs e){
        one=new Mutex(true,@"Local\SimonStudio_Desktop_01",out bool first);
        if(!first){MessageBox.Show("Simon Studio уже запущена.");Shutdown();return;}
        base.OnStartup(e);
    }
    protected override void OnExit(ExitEventArgs e){one?.Dispose();base.OnExit(e);}
}
