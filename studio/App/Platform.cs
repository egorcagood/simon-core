using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace Studio;
internal static class Platform
{
    public static List<Step> Games(){
        string root=(Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam","SteamPath","") as string??"").Replace('/','\\');
        return Steam.Discover(root);
    }
    public static void Run(Step s){
        Rules.ValidateStep(s);
        if(s.Kind=="calculator"){
            using var calc=Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"calc.exe")){UseShellExecute=false});
            return;
        }
        if(s.Kind=="volume"){AudioLevel.Set(int.Parse(s.Target)/100f);return;}
        if(s.Kind=="app"&&!File.Exists(s.Target))throw new FileNotFoundException();
        if(s.Kind=="steam"&&!Games().Any(x=>x.Target==s.Target))throw new FileNotFoundException();
        string file=s.Kind=="steam"?"steam://rungameid/"+s.Target:s.Target;
        var info=new ProcessStartInfo(file){UseShellExecute=s.Kind!="app"};
        if(s.Kind=="app")info.WorkingDirectory=Path.GetDirectoryName(file)!;
        using var p=Process.Start(info);
    }
}

internal static class AudioLevel
{
    [ComImport,Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevices{ void EnumAudioEndpoints(); void GetDefaultAudioEndpoint(int dataFlow,int role,out IEndpoint endpoint); }
    [ComImport,Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IEndpoint{void Activate(ref Guid id,uint flags,IntPtr activation,[MarshalAs(UnmanagedType.Interface)]out IVolume volume);}
    [ComImport,Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IVolume{
        void RegisterControlChangeNotify(); void UnregisterControlChangeNotify(); void GetChannelCount(); void SetMasterVolumeLevel();
        void SetMasterVolumeLevelScalar(float value,ref Guid context);
    }
    public static void Set(float amount){
        if(amount is <0 or >1)throw new ArgumentException();
        var devices=(IDevices)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("BCDE0395-E52F-467C-8E3D-C4579291692E"))!)!;
        devices.GetDefaultAudioEndpoint(0,1,out var endpoint);
        var iid=typeof(IVolume).GUID;var context=Guid.Empty;
        endpoint.Activate(ref iid,23,0,out var volume);
        volume.SetMasterVolumeLevelScalar(amount,ref context);
    }
}
