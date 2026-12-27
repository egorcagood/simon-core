using System.Text.RegularExpressions;
namespace Studio;

public static class Replies
{
    static readonly Dictionary<string,string[]> Pools=new(){
        ["web"]=["Ютуб открыт. Один ролик, да? Я запомнил.","Открываю Ютуб. Моргнёшь — уже утро.","Ютуб открыт. Увидимся через три часа."],
        ["calculator"]=["Калькулятор открыт. Думаю, пальцев бы хватило.","Калькулятор открыт. Считай, пока есть что.","Открыл калькулятор. С тебя проценты."],
        ["other"]=["Готово. Ещё поручения?","Сделано. С меня хватит работы на сегодня.","Команда выполнена. Пойду отдыхать."]
    };
    static readonly Dictionary<string,string> Last=new();
    public static string Pick(Rule rule){
        if(!rule.Shuffle)return string.IsNullOrWhiteSpace(rule.Reply)?"Команда передана.":rule.Reply;
        string group=rule.Steps.Length==1?rule.Steps[0].Kind:"other";
        if(group=="web"&&rule.Steps[0].Target!="https://www.youtube.com/"||!Pools.ContainsKey(group))group="other";
        lock(Last){
            var choices=Pools[group].Where(x=>x!=Last.GetValueOrDefault(group)).ToArray();
            return Last[group]=choices[Random.Shared.Next(choices.Length)];
        }
    }
    public static Rule? For(Profile profile,string verb){
        string? phrase=verb switch{
            "WATCH"=>"открой ютуб","RELAX"=>"пора деградировать",
            "MONEY"=>"пора считать деньги","MATH"=>"открой калькулятор",_=>null};
        if(phrase==null)return null;
        var rule=profile.Rules.FirstOrDefault(r=>r.Phrases.Any(p=>Rules.Clean(p)==phrase));
        if(rule==null&&verb=="WATCH")rule=profile.Rules.FirstOrDefault(r=>r.Phrases.Any(p=>Rules.Clean(p)=="ютуб"));
        if(rule is not {Enabled:true,Steps.Length:1})return null;
        bool allowed=verb is "WATCH" or "RELAX"
            ?rule.Steps[0] is {Kind:"web",Target:"https://www.youtube.com/"}
            :rule.Steps[0] is {Kind:"calculator",Target:"calc"};
        return allowed?rule:null;
    }
}
public sealed class LinkCheck
{
    string? pending;
    long deadline;
    public string? Accept(string line,long now){
        pending=null;
        if(!Regex.IsMatch(line,@"\ACHECK [0-9a-f]{32}\z"))return null;
        deadline=now+1350;
        return pending=line[6..];
    }
    public string? Consume(string line,long now){
        var nonce=pending;
        pending=null;
        string[] fields=line.Split(' ');
        if(nonce==null||now>deadline||fields.Length!=2||fields[1]!=nonce)return null;
        return fields[0] is "MONEY" or "MATH" or "WATCH" or "RELAX"?fields[0]:null;
    }
}
