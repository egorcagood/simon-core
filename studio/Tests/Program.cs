using Studio;
using System.Text.Json;
int passed=0;
void Check(bool ok,string test) { if(!ok) throw new Exception(test); ++passed; }
void Reject(Action f) { try {f();} catch(ArgumentException){passed++;return;} throw new Exception("Unsafe input accepted"); }
var cs = new Step("steam","730","Counter-Strike 2");
var game = new Rule(["игра","запусти контру"],[cs],"Запускаю!",true);
var cfg=new Profile([game],"С иронией","","");
Rules.Validate(cfg);
var chat=new Dialogue();
Check(chat.Route("игра",true,cfg,0).Kind=="ignore","no wake");
Check(chat.Route("Саймон!",true,cfg,1).Kind=="wake","wake");
Check(chat.Route("Игра.",true,cfg,2).Rule==game,"command");
Check(chat.Route("Саймон запусти контру",true,cfg,3).Rule==game,"one breath");
Check(chat.Route("ну стоп пожалуйста",true,cfg,4).Kind=="stop","stop");
Check(chat.Route("продолжай",true,cfg,5).Kind=="ignore","reset");
Check(chat.Route("Саймон который час",true,cfg,6).Kind=="clock","return");
Check(chat.Route("Саймон скажи слово стоп",true,cfg,7).Kind=="ask","not stop");
chat.Follow(8);
Check(chat.Route("Привет",true,cfg,10).Kind=="ask","dialogue");
chat.Follow(10);
Check(chat.Route("игра",true,cfg,11).Kind=="ask","no action in follow-up");
Check(chat.Route("контра",true,cfg,17).Kind=="ignore","window expired");
Check(chat.Route("Саймон игра",true,cfg with {Rules=[game with{Enabled=false}]},20).Kind=="ignore","disabled");
Check(chat.Route("игра",false,cfg,21).Rule==game,"typed");
foreach(var invalid in new[]{"стоп","Саймон стоп","время","Саймон","СТОП, пожалуйста","игра!"})
    Reject(()=>Rules.Validate(cfg with {Rules=[game, game with {Phrases=[invalid]}]}));
foreach(var url in new[]{"file:///game","javascript:foo","https://x@example.org/","http://example.org","steam://install/10"})
    Reject(()=>Rules.ValidateStep(new Step("web",url,"web")));
foreach(var id in new[]{"0","-1","730 --extra","730/","abc"}) Reject(()=>Rules.ValidateStep(cs with {Target=id}));
Reject(()=>Rules.ValidateStep(new Step("script","text","cmd")));
Reject(()=>Rules.ValidateStep(new Step("app","cmd.exe","app")));
Check(Steam.Parse("\"appid\" \"730\"\n\"name\" \"Counter-Strike 2\"") == cs,"Steam manifest");
Check(Steam.Parse("\"appid\" \"123;run\"") is null,"invalid Steam manifest");
Check(Steam.Suggest("открой кс 2 в стиме",[cs])==cs,"CS2 suggestion");
Check(Steam.Suggest("сделай что-нибудь",[cs]) is null,"no invented targets");
var path=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N"),"settings.json");
Store.Save(path,cfg);
Check(Store.Load(path).Rules[0].Steps[0]==cs,"roundtrip");
File.Delete(path);Directory.Delete(Path.GetDirectoryName(path)!);
Check(!JsonSerializer.Serialize(Profile.Fresh()).Contains(Environment.UserName+"\\",StringComparison.OrdinalIgnoreCase),"clean template");

if(args.Length==2) {
    using var model=new Brain(args[0],args[1]);
    using var timeout=new CancellationTokenSource(TimeSpan.FromSeconds(100));
    var result=await model.Ask("Сколько будет два плюс два? Ответь цифрой.",cfg,[],timeout.Token);
    Check(result.Contains('4'),"model output");
    using var cancel=new CancellationTokenSource();
    cancel.Cancel();
    try{ await model.Ask("Прервано",cfg,[],cancel.Token);throw new Exception("pre-cancel ignored"); }
    catch(OperationCanceledException){}
    using var interrupt=new CancellationTokenSource(TimeSpan.FromMilliseconds(40));
    try{ await model.Ask("Расскажи длинную историю про созвездия.",cfg,[],interrupt.Token);throw new Exception("interrupt ignored"); }
    catch(OperationCanceledException){}
    var after=await model.Ask("Сколько будет три плюс три? Ответь цифрой.",cfg,[],timeout.Token);
    Check(after.Contains('6'),"answer after cancellation");
    var suggested=await model.Suggest("Хочу сыграть в футбол", [cs, new Step("steam","1","Football Manager")],timeout.Token);
    Check(suggested?.Label=="Football Manager","local game suggestion");
    Console.WriteLine("AI game suggestion OK");
    Console.WriteLine("Local inference, cancellation and second request OK");
}
var fresh=Profile.Fresh();
Rules.Validate(fresh);
Check(new Dialogue().Route("Саймон открой юту",true,fresh,1).Kind=="run","short command");
Check(new Dialogue().Route("Саймон открой эту",true,fresh,1).Kind=="ask","similar words");
var humor=fresh.Rules.First(x=>x.Phrases.Contains("пора деградировать"));
string prev="";
for(int i=0;i<20;i++){string line=Replies.Pick(humor);Check(line!=prev,"rotation");prev=line;}
Check(Replies.Pick(game)=="Запускаю!","custom reply");
var gate=new LinkCheck();
var token=new string('a',32);
Check(gate.Accept("CHECK "+token,0)==token,"challenge");
Check(gate.Consume("WATCH "+token,1)=="WATCH","matching response");
Check(gate.Consume("WATCH "+token,2)==null,"one shot");
gate.Accept("CHECK "+token,1);
Check(gate.Consume("MATH "+token,1500)==null,"expired");
gate.Accept("CHECK "+token,1);
Check(gate.Consume("SHELL "+token,2)==null&&gate.Consume("WATCH "+token,3)==null,"unknown consumes challenge");
gate.Accept("CHECK "+token,1);
Check(gate.Consume("MATH "+new string('b',32),2)==null,"wrong id");
Check(Replies.For(fresh,"MONEY")?.Steps[0].Kind=="calculator","preset");
Check(Replies.For(fresh,"WATCH")!=null&&Replies.For(fresh,"SHELL")==null,"fixed list");
foreach(var changed in new[]{humor with{Enabled=false},humor with{Steps=[cs]},humor with{Steps=[..humor.Steps,cs]},humor with{Steps=[new("web","https://example.com/","Link")]}})
    Check(Replies.For(cfg with{Rules=[changed]},"RELAX")==null,"no custom remote action");
Console.WriteLine($"OK · {passed} checks");
