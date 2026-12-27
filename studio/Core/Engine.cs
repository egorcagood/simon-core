using System.Text.Json;
using System.Text.RegularExpressions;
namespace Studio;

public sealed record Step(string Kind,string Target,string Label)
{
    public override string ToString() => Kind switch {
        "steam"=>"Steam  ·  "+Label, "web"=>"Сайт  ·  "+Target, "volume"=>"Громкость  ·  "+Target+"%",
        _=>"Программа  ·  "+Label
    };
}
public sealed record Rule(string[] Phrases, Step[] Steps, string Reply, bool Enabled,bool Shuffle=false)
{
    public string Title=>"Саймон, "+Phrases[0];
    public string Subtitle=>(Enabled?"":"Отключено  ·  ")+Steps[0]+(Steps.Length>1?"  +"+(Steps.Length-1):"");
}
public sealed record Profile(Rule[] Rules,string Style,string Instructions,string Voice)
{
    public static Profile Fresh()=>new([
        new(["ютуб","открой ютуб"],[new("web","https://www.youtube.com/","YouTube")],"Открываю Ютуб.",true),
        new(["игра","запусти контру","включи кс два"],[new("steam","730","Counter-Strike 2")],"Запускаю, киберспортсмен.",false),
        new(["пора деградировать"],[new("web","https://www.youtube.com/","YouTube")],"Ютуб открыт.",true,true),
        new(["пора считать деньги"],[new("calculator","calc","Калькулятор")],"Готово.",true,true),
        new(["открой калькулятор"],[new("calculator","calc","Калькулятор")],"Калькулятор открыт.",true)
    ],"С иронией","","");
}
public static class Rules
{
    public static string Clean(string s)=>Regex.Replace(s.ToLowerInvariant().Replace('ё','е'),@"[^\p{L}\p{N}]+"," ").Trim();
    static readonly string[] StopWords=["стоп","замолчи","остановись","молчи","хватит","stop"];
    static readonly string[] Fillers=["ну","да","пожалуйста","все","уже","эй","ладно","так","хорошо"];
    public static bool Stop(string phrase) {
        var w=phrase.Split(' ',StringSplitOptions.RemoveEmptyEntries);
        return w.Length<=6 && w.Any(StopWords.Contains) && w.All(x=>StopWords.Contains(x)||Fillers.Contains(x));
    }
    public static bool Clock(string s)=>s is "время" or "который час" or "сколько времени" or "сколько сейчас времени";
    public static void Validate(Profile cfg)
    {
        if(cfg.Rules.Length>100||cfg.Instructions.Length>600||cfg.Style.Length>60||cfg.Voice.Length>200) throw new ArgumentException("Проверьте длину настроек.");
        var all=new HashSet<string>();
        foreach(var rule in cfg.Rules){
            if(rule.Phrases.Length is <1 or >8||rule.Steps.Length is <1 or >6||rule.Reply.Length>180)
                throw new ArgumentException("Нужны 1–8 фраз и 1–6 действий. Ответ до 180 символов.");
            foreach(var raw in rule.Phrases) {
                var s=Clean(raw);
                if(s.Length is <2 or >90 || s.Split(' ')[0] is "саймон" or "сайман" or "simon" || Stop(s)||Clock(s))
                    throw new ArgumentException("Введите фразу без имени. «Стоп» и время зарезервированы.");
                if(!all.Add(s)) throw new ArgumentException("Фраза «"+s+"» уже используется.");
            }
            foreach(var a in rule.Steps) ValidateStep(a);
        }
    }
    public static void ValidateStep(Step step)
    {
        var target=step.Target;
        if(target.Length is <1 or >1500 || step.Label.Length>240 || target.Any(char.IsControl))
            throw new ArgumentException("Проверьте действие.");
        switch(step.Kind){
            case "calculator" when target=="calc":return;
            case "steam" when Regex.IsMatch(target,@"^[1-9][0-9]{0,9}$") && uint.TryParse(target,out _):return;
            case "web" when Uri.TryCreate(target,UriKind.Absolute,out var u) && u.Scheme=="https" &&
                !string.IsNullOrWhiteSpace(u.Host) && u.UserInfo=="" && !target.Contains('\\'):return;
            case "volume" when Regex.IsMatch(target,@"^(100|[1-9]?[0-9])$"):return;
            case "app" when ApprovedApp(target):return;
            default:throw new ArgumentException("Выберите игру, приложение, громкость 0–100 или полный HTTPS-адрес.");
        }
    }
    static bool ApprovedApp(string path)
    {
        if(!OperatingSystem.IsWindows()||!Regex.IsMatch(path,@"^[a-zA-Z]:\\")||path[2..].Contains(':')
            || !path.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)||Path.GetFullPath(path)!=path) return false;
        var windows=Environment.GetFolderPath(Environment.SpecialFolder.Windows);
        if(path.StartsWith(windows+@"\",StringComparison.OrdinalIgnoreCase))return false;
        return !new[]{"cmd","powershell","pwsh","reg","mshta","rundll32","wscript","cscript","wt","ssh","bash","wsl"}
            .Contains(Path.GetFileNameWithoutExtension(path),StringComparer.OrdinalIgnoreCase);
    }
}
public static class Store
{
    public static Profile Load(string path) {
        if(!File.Exists(path))return Profile.Fresh();
        if(new FileInfo(path).Length>2000000)throw new InvalidDataException();
        var profile=JsonSerializer.Deserialize<Profile>(File.ReadAllText(path))??throw new InvalidDataException();
        Rules.Validate(profile);return profile;
    }
    public static void Save(string path,Profile cfg) {
        Rules.Validate(cfg);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temp=path+"."+Guid.NewGuid().ToString("N");
        try { File.WriteAllText(temp,JsonSerializer.Serialize(cfg));File.Move(temp,path,true); }
        finally { File.Delete(temp); }
    }
}
public sealed record Intent(string Kind,string Text="",Rule? Rule=null);
public sealed class Dialogue
{
    double until;
    bool armed;
    public void Reset(){until=0;armed=false;}
    public void Follow(double now){until=now+5;armed=false;}
    public Intent Route(string input,bool voice,Profile cfg,double now)
    {
        var s=Rules.Clean(input);
        var named=Regex.IsMatch(s,@"^(саймон|сайман|simon)( |$)");
        if(named) s=Regex.Replace(s,@"^\S+\s*","");
        if(Rules.Stop(s)){Reset();return new("stop");}
        if(named&&s==""){armed=true;until=now+6;return new("wake");}
        if(s==""||voice&&!named&&now>=until)return new("ignore");
        var actions=!voice||named||armed&&now<until;
        Reset();
        if(Rules.Clock(s))return new("clock");
        if(actions)foreach(var rule in cfg.Rules)
            if(rule.Phrases.Any(x=>Rules.Clean(x)==s))
                return rule.Enabled?new("run",s,rule):new("ignore");
        if(actions && Regex.IsMatch(s,@"^(открой|включи|запусти|покажи) (юту|ютю|ютуб|ютюб|ютьюб|ютуп|ютюп|ю туб|youtube)$")
            && Replies.For(cfg,"WATCH") is Rule youtube)return new("run",s,youtube);
        return new("ask",named?s:input.Trim());
    }
}
public static class Steam
{
    static string Field(string body,string name)=>Regex.Match(body,"\""+name+"\"\\s*\"([^\"\\r\\n]{1,180})\"",
        RegexOptions.IgnoreCase,TimeSpan.FromMilliseconds(100)).Groups[1].Value;
    public static Step? Parse(string acf) {
        var id=Field(acf,"appid");var title=Field(acf,"name");
        if(!Regex.IsMatch(id,@"^[1-9][0-9]{0,9}$")||!uint.TryParse(id,out _)||title=="")return null;
        return new("steam",id,title);
    }
    public static List<Step> Discover(string root){
        var games=new Dictionary<string,Step>();
        if(!OperatingSystem.IsWindows()||!Regex.IsMatch(root,@"^[A-Za-z]:\\"))return [];
        var dirs=new HashSet<string>(StringComparer.OrdinalIgnoreCase){root};
        try {
            var index=Path.Combine(root,"steamapps","libraryfolders.vdf");
            if(new FileInfo(index).Length<1000000)foreach(var line in File.ReadLines(index)) {
                var value=Field(line,"path").Replace(@"\\",@"\");
                if(Regex.IsMatch(value,@"^[A-Za-z]:\\")&&dirs.Count<32)dirs.Add(value);
            }
        }catch(IOException){}catch(UnauthorizedAccessException){}
        foreach(var dir in dirs)try {
            foreach(var file in Directory.EnumerateFiles(Path.Combine(dir,"steamapps"),"appmanifest_*.acf").Take(2000)) {
                if(new FileInfo(file).Length>2000000)continue;
                var data=File.ReadAllText(file);var game=Parse(data);
                if(game!=null&&Path.GetFileName(file)=="appmanifest_"+game.Target+".acf" &&
                   int.TryParse(Field(data,"StateFlags"),out var state)&&(state&4)!=0)
                    games[game.Target]=game;
            }
        }catch(IOException){}catch(UnauthorizedAccessException){}
        return games.Values.OrderBy(x=>x.Label).ToList();
    }
    public static Step? Suggest(string request,IEnumerable<Step> games){
        var q=" "+Rules.Clean(request)+" ";
        if(Regex.IsMatch(q,@" (?:кс ?2|кс два|контр[ау]|кс|cs ?2|counter strike 2) "))return games.FirstOrDefault(g=>g.Target=="730");
        var hits=games.Where(g=>q.Contains(" "+Rules.Clean(g.Label)+" ")).ToList();
        return hits.Count==1?hits[0]:null;
    }
}
