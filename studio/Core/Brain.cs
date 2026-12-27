using System.Diagnostics;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text.Json;

namespace Studio;
public sealed class Brain(string executable,string model):IDisposable
{
    readonly HttpClient http=new(new HttpClientHandler{UseProxy=false,AllowAutoRedirect=false}){Timeout=TimeSpan.FromSeconds(100)};
    readonly SemaphoreSlim gate = new(1,1);
    Process? process;
    string address="";
    bool closed;
    async Task Start(CancellationToken token)
    {
        if(closed)throw new ObjectDisposedException(nameof(Brain));
        if(process==null || process.HasExited){
            process?.Dispose();
            using var portPicker=new TcpListener(IPAddress.Loopback,0);
            portPicker.Start();
            var port=((IPEndPoint)portPicker.LocalEndpoint).Port;
            portPicker.Stop();
            var secret=Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
            address="http://127.0.0.1:"+port;
            http.DefaultRequestHeaders.Authorization=new AuthenticationHeaderValue("Bearer",secret);
            var info=new ProcessStartInfo(executable){WorkingDirectory=Path.GetDirectoryName(executable)!,UseShellExecute=false,
                CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true};
            foreach(var key in info.Environment.Keys.Where(x=>x.StartsWith("LLAMA_")||x.StartsWith("HF_")||x.StartsWith("GGML_")).ToArray())
                info.Environment.Remove(key);
            info.Environment["LLAMA_API_KEY"]=secret;
            foreach(var arg in new[]{"--model",model,"--host","127.0.0.1","--port",port.ToString(),"--offline","--no-webui",
                "--parallel","1","--ctx-size","3072","--threads",Math.Clamp(Environment.ProcessorCount/2,2,6).ToString(),
                "--log-disable","-ngl","0"})info.ArgumentList.Add(arg);
            process=Process.Start(info)??throw new InvalidOperationException();
            process.BeginErrorReadLine();process.BeginOutputReadLine();
        }
        for(int i=0;i<360;i++){
            token.ThrowIfCancellationRequested();
            if(process.HasExited)throw new InvalidOperationException("Модель завершила работу.");
            try {
                using var ping=await http.GetAsync(address+"/health",token);
                if(ping.IsSuccessStatusCode)return;
            }catch(HttpRequestException){}
            await Task.Delay(250,token);
        }
        throw new TimeoutException();
    }
    public async Task<string> Ask(string text,Profile profile,IReadOnlyList<(string q,string a)> history,CancellationToken token)
    {
        var prompt="Ты Саймон, локальный голосовой помощник на компьютере. Говори по-русски, коротко, без разметки. "+
            "Не утверждай, что запустил программу или выполнил действие. Нет доступа к интернету. Характер: "+profile.Style+
            ". "+profile.Instructions;
        var messages=new List<object>{new{role="system",content=prompt}};
        foreach(var (q,a) in history.TakeLast(2)){
            messages.Add(new{role="user",content=q[..Math.Min(350,q.Length)]});
            messages.Add(new{role="assistant",content=a[..Math.Min(350,a.Length)]});
        }
        messages.Add(new{role="user",content=text});
        return await Complete(messages,120,0.55,token);
    }
    public async Task<Step?> Suggest(string request,List<Step> games,CancellationToken token)
    {
        var shortList=games.Take(70).ToList();
        if(shortList.Count==0)return null;
        var choices=string.Join("\n",shortList.Select((s,i)=>(i+1)+". "+s.Label[..Math.Min(s.Label.Length,50)]));
        var reply=await Complete([new {role="system",content="You recommend installed games for a Russian-speaking player. Match by meaning or genre, not just spelling. For example, футбол means football or soccer, гонки means racing. Pick the best matching game from the numbered list. If unrelated, return 0. Output only one number."},
            new{role="user",content="Games:\n"+choices+"\nPlayer request: "+request+"\nNumber:"}],8,0,token);
        return int.TryParse(reply.Trim().TrimEnd('.'),out int n)&&n>0&&n<=shortList.Count?shortList[n-1]:null;
    }
    async Task<string> Complete(List<object> messages,int count,double temperature,CancellationToken token)
    {
        await gate.WaitAsync(token);
        try{
            await Start(token);
            using var response=await http.PostAsJsonAsync(address+"/v1/chat/completions",new{messages,temperature,max_tokens=count,stream=false},token);
            response.EnsureSuccessStatusCode();
            using var json=JsonDocument.Parse(await response.Content.ReadAsStringAsync(token));
            string answer=json.RootElement.GetProperty("choices")[0].GetProperty("message").GetProperty("content").GetString()?.Trim()??"";
            if(answer.Length==0)throw new InvalidDataException();
            return answer[..Math.Min(answer.Length,800)];
        }finally{gate.Release();}
    }
    public void Dispose(){
        closed=true;
        try{if(process is {HasExited:false})process.Kill(true);}catch(InvalidOperationException){}
        process?.Dispose();http.Dispose();
    }
}
