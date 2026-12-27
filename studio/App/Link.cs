using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows;

namespace Studio;
public partial class MainWindow
{
    Process? connected;
    void DisconnectLink(){
        var proc=connected;
        connected=null;
        try{if(proc!=null&&!proc.HasExited)proc.Kill();}catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
    }
    static async Task<string> Frame(StreamReader reader){
        var buf=new char[64];
        for(int i=0;i<buf.Length;i++){
            if(await reader.ReadAsync(buf.AsMemory(i,1))!=1)throw new EndOfStreamException();
            if(buf[i]=='\n')return new string(buf,0,i);
            if(buf[i]<' '||buf[i]>'~')throw new InvalidDataException();
        }
        throw new InvalidDataException();
    }
    async void ToggleLink(object sender,RoutedEventArgs e){
        if(connected!=null){
            DisconnectLink();
            LinkButton.Content="Подключить свой сервер";
            LinkState.Text="Отключено";
            return;
        }
        var info=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"OpenSSH","ssh.exe")){
            UseShellExecute=false,RedirectStandardOutput=true,RedirectStandardInput=true,
            StandardInputEncoding=new UTF8Encoding(false),CreateNoWindow=true};
        foreach(var arg in new[]{"-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
            "-o","ClearAllForwardings=yes","-o","ForwardAgent=no","-o","ConnectTimeout=7",
            "-o","ServerAliveInterval=8","-o","ServerAliveCountMax=2","simon-studio",
            "/usr/bin/python3 -I -B .local/share/simon-installer/app/installer/studio_link.py"})
            info.ArgumentList.Add(arg);
        using var proc=new Process{StartInfo=info};
        connected=proc;
        LinkButton.Content="Отключить";
        LinkState.Text="Подключение…";
        try{
            if(!proc.Start())return;
            proc.StandardInput.NewLine="\n";
            proc.StandardInput.AutoFlush=true;
            if(await Frame(proc.StandardOutput).WaitAsync(TimeSpan.FromSeconds(18))!="READY studio"||proc!=connected)return;
            LinkState.Text="Сервер подключён";
            var gate=new LinkCheck();
            while(proc==connected){
                string line=await Frame(proc.StandardOutput);
                var tag=gate.Accept(line,Environment.TickCount64);
                if(tag==null||proc!=connected)return;
                await proc.StandardInput.WriteLineAsync("OK "+tag);
                line=await Frame(proc.StandardOutput).WaitAsync(TimeSpan.FromSeconds(2));
                var verb=gate.Consume(line,Environment.TickCount64);
                if(verb==null||proc!=connected||closing)return;
                var rule=Replies.For(profile,verb);
                string output="FAIL "+tag;
                if(rule!=null){
                    try{
                        Platform.Run(rule.Steps[0]);
                        output="DONE "+tag+" "+Convert.ToBase64String(Encoding.UTF8.GetBytes(Replies.Pick(rule)));
                    }catch(Exception){LinkState.Text="Сервер подключён. Не удалось открыть приложение.";}
                }
                await proc.StandardInput.WriteLineAsync(output);
            }
        }catch(Exception){ /* Never surface private SSH diagnostics in the UI. */ }
        finally{
            if(connected==proc){
                DisconnectLink();
                LinkButton.Content="Подключить свой сервер";
                LinkState.Text="Нет соединения. Проверьте OpenSSH, профиль simon-studio и сервер.";
            }
        }
    }
}
