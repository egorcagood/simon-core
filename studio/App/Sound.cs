using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;

namespace Studio;
internal static class Sound
{
    const string Dll="libvosk.dll";
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern void vosk_set_log_level(int n);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern IntPtr vosk_model_new([MarshalAs(UnmanagedType.LPUTF8Str)]string dir);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern IntPtr vosk_recognizer_new(IntPtr model,float rate);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern void vosk_model_free(IntPtr p);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern void vosk_recognizer_free(IntPtr p);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern void vosk_recognizer_reset(IntPtr p);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern int vosk_recognizer_accept_waveform(IntPtr p,IntPtr data,int size);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern IntPtr vosk_recognizer_result(IntPtr p);
    [DllImport(Dll,CallingConvention=CallingConvention.Cdecl)]static extern IntPtr vosk_recognizer_partial_result(IntPtr p);

    [StructLayout(LayoutKind.Sequential,Pack=2)]struct Format {
        internal ushort tag,channels;
        internal uint rate,bytes;
        internal ushort align,bits,extra;
    }
    [StructLayout(LayoutKind.Sequential)]struct Header {
        internal IntPtr data; internal uint size,recorded; internal UIntPtr user;
        internal uint flags,loops; internal IntPtr next,reserved;
    }
    [DllImport("winmm.dll")]static extern uint waveInOpen(out IntPtr mic,uint device,ref Format f,IntPtr callback,IntPtr instance,uint flags);
    [DllImport("winmm.dll")]static extern uint waveInPrepareHeader(IntPtr mic,IntPtr h,int length);
    [DllImport("winmm.dll")]static extern uint waveInAddBuffer(IntPtr mic,IntPtr h,int length);
    [DllImport("winmm.dll")]static extern uint waveInStart(IntPtr mic);
    [DllImport("winmm.dll")]static extern uint waveInReset(IntPtr mic);
    [DllImport("winmm.dll")]static extern uint waveInUnprepareHeader(IntPtr mic,IntPtr h,int length);
    [DllImport("winmm.dll")]static extern uint waveInClose(IntPtr mic);
    static void Check(uint rc){if(rc!=0)throw new IOException("Ошибка микрофона "+rc);}
    static string Result(IntPtr raw,string key){
        using var parsed=JsonDocument.Parse(Marshal.PtrToStringUTF8(raw)??"{}");
        return parsed.RootElement.TryGetProperty(key,out var entry)?entry.GetString()??"":"";
    }

    public static void Listen(Action onReady,Action<string> words,Func<int> generation,CancellationToken token)
    {
        var f=new Format{tag=1,channels=1,rate=16000,bytes=32000,align=2,bits=16};
        int size=Marshal.SizeOf<Header>();
        var buffers=new List<(IntPtr header,IntPtr data)>();
        IntPtr model=0,rec=0,mic=0;
        try{
            vosk_set_log_level(-1);
            model=vosk_model_new(Path.Combine(AppContext.BaseDirectory,"ru"));
            if(model==0)throw new InvalidDataException();
            rec=vosk_recognizer_new(model,16000);
            if(rec==0)throw new InvalidDataException();
            token.ThrowIfCancellationRequested();
            Check(waveInOpen(out mic,uint.MaxValue,ref f,0,0,0));
            for(int n=0;n<16;n++){
                var p=Marshal.AllocHGlobal(size);
                var data=Marshal.AllocHGlobal(1600);
                buffers.Add((p,data));
                Marshal.StructureToPtr(new Header{data=data,size=1600},p,false);
                Check(waveInPrepareHeader(mic,p,size));Check(waveInAddBuffer(mic,p,size));
            }
            Check(waveInStart(mic));
            onReady();
            int i=0,frames=0,version=generation();
            long last=Environment.TickCount64;
            while(!token.IsCancellationRequested){
                var h=buffers[i].header;
                var hdr=Marshal.PtrToStructure<Header>(h);
                if((hdr.flags&1)==0){
                    if(Environment.TickCount64-last>3000)throw new IOException();
                    Thread.Sleep(6);continue;
                }
                last=Environment.TickCount64;
                if(version!=generation()){version=generation();vosk_recognizer_reset(rec);frames=0;}
                if(hdr.recorded==0||hdr.recorded>hdr.size)throw new IOException();
                int final=vosk_recognizer_accept_waveform(rec,hdr.data,(int)hdr.recorded);
                Check(waveInAddBuffer(mic,h,size));
                i=(i+1)%buffers.Count;
                if(final<0)throw new InvalidDataException();
                frames++;
                if(final==1){
                    var text=Result(vosk_recognizer_result(rec),"text");
                    if(text.Length>0)words(text);
                    frames=0;
                }else if(frames%2==0){
                    var part=Rules.Clean(Result(vosk_recognizer_partial_result(rec),"partial"));
                    if(Rules.Stop(part)){vosk_recognizer_reset(rec);words("стоп");frames=0;}
                    else if(frames>=400){vosk_recognizer_reset(rec);frames=0;}
                }
            }
        }finally{
            if(mic!=0){
                waveInReset(mic);
                foreach(var (header,data) in buffers){
                    if(waveInUnprepareHeader(mic,header,size)==33)continue;
                    Marshal.FreeHGlobal(header);Marshal.FreeHGlobal(data);
                }
                waveInClose(mic);
            }
            if(rec!=0)vosk_recognizer_free(rec);
            if(model!=0)vosk_model_free(model);
        }
    }
}

internal sealed class Speaker
{
    dynamic? synth;
    public readonly List<string> Names=[];
    public Speaker(){
        try{
            synth=Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpVoice")!);
            dynamic voices=synth!.GetVoices();
            for(int i=0;i<voices.Count;i++)Names.Add((string)voices.Item(i).GetDescription());
        }catch{ synth=null; }
    }
    public void Cancel(){
        try{ if(synth!=null)synth.Speak("",3|16); }catch(COMException){}
    }
    public async Task Say(string text,string name,CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        if(synth==null||name=="Без голоса"||text.Length==0)return;
        var index=Names.IndexOf(name);
        if(index<0)index=Names.FindIndex(x=>x.Contains("Russian",StringComparison.OrdinalIgnoreCase)||x.Contains("Ирина")||x.Contains("Irina"));
        if(index>=0)synth!.Voice=synth!.GetVoices().Item(index);
        synth!.Speak(text,1|2|16);
        while(!(bool)synth!.WaitUntilDone(0))await Task.Delay(60,token);
    }
}
