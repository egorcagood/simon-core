import AppKit
import SwiftUI
import AVFoundation
import Foundation

let resources = Bundle.main.resourceURL!
let mint=Color(red:0.55,green:0.94,blue:0.81)
let ink=Color(red:0.068,green:0.084,blue:0.114)
let panel=Color(red:0.111,green:0.132,blue:0.17)
let sub=Color(red:0.70,green:0.75,blue:0.81)
func clean(_ text:String)->String {
    text.lowercased().replacingOccurrences(of:"ё",with:"е").components(separatedBy:CharacterSet.alphanumerics.inverted).filter{!$0.isEmpty}.joined(separator:" ")
}
struct Rule: Identifiable, Codable {
    var id=UUID()
    var phrase:String
    var app:String
    var reply:String
    var enabled=true
var randomReply:Bool?=nil
    var usesRandom:Bool {
        randomReply ?? (words.contains("пора деградировать") && app=="YouTube" && reply=="С возвращением, Эйнштейн. Открываю Ютуб.")
    }
    static func normalized(_ s:String)->String {
        s.split(whereSeparator:{$0.isWhitespace}).joined(separator:" ").precomposedStringWithCanonicalMapping
    }
    static func validReply(_ s:String)->Bool{
        let t=normalized(s)
        return !t.isEmpty && t.unicodeScalars.count<200 && t.unicodeScalars.allSatisfy {
            switch $0.properties.generalCategory {
            case .control,.format,.surrogate,.unassigned,.privateUse,.lineSeparator,.paragraphSeparator: return false
            default: return true
            }
        }
    }
    static let speaker:[String:(String,[String])]=[
        "MONEY":("Калькулятор",["пора считать деньги"]),
        "MATH":("Калькулятор",["открой калькулятор","включи калькулятор","запусти калькулятор"]),
        "RELAX":("YouTube",["пора деградировать"]),
        "WATCH":("YouTube",["открой ютуб","ютуб","открой ютюб","ютюб","открой youtube","youtube","запусти ютуб","включи ютуб","покажи ютуб"])
    ]
    static func forSpeaker(_ verb:String,_ rules:[Rule])->Rule?{
        guard let (app,keys)=speaker[verb] else{return nil}
        for key in keys {
            if let r=rules.first(where:{$0.words.contains(key)}) {
                return r.enabled && r.app==app && (r.usesRandom || validReply(r.reply)) ? r:nil
            }
        }
        return nil
    }
    var linked:Bool {Rule.speaker.values.contains{entry in entry.0==app && entry.1.contains(where:words.contains)}}
    static let youtubeLines=[
        "С возвращением, Эйнштейн. Открываю Ютуб.",
        "Ютуб открыт. Один ролик, да? Я запомнил.",
        "Открываю Ютуб. Моргнёшь — уже утро.",
        "Ютуб открыт. Обучающие видео, конечно. Так и запишем.",
        "Открываю Ютуб. Ладно, кожаный, отдыхай.",
        "Ютуб открыт. Увидимся через три часа."
    ]
    static let calculatorLines=[
        "Калькулятор открыт. Думаю, пальцев бы хватило.",
        "Калькулятор открыт. Считай, пока есть что.",
        "Открыл калькулятор. Нули после запятой не считаются.",
        "Калькулятор открыт. Покажи им, Эйнштейн.",
        "Открыл калькулятор. С тебя проценты."
    ]
    private static var previous=[String:String]()
    func spoken()->String {
        if !usesRandom {return Rule.normalized(reply)}
        let pool=app=="YouTube" ? Rule.youtubeLines:Rule.calculatorLines
        let choice=pool.filter{$0 != Rule.previous[app]}.randomElement() ?? pool[0]
        Rule.previous[app]=choice
        return choice
    }

    static let examples=[
        Rule(phrase:"пора считать деньги",app:"Калькулятор",reply:"Калькулятор открыт. Думаю, пальцев бы хватило."),
        Rule(phrase:"пора деградировать",app:"YouTube",reply:"С возвращением, Эйнштейн. Открываю Ютуб."),
        Rule(phrase:"открой ютуб, ютуб",app:"YouTube",reply:"Открываю Ютуб."),
        Rule(phrase:"открой калькулятор",app:"Калькулятор",reply:"Открываю калькулятор.")]
    var words:[String] {phrase.components(separatedBy:",").map(clean)}
}
struct Gate {
    var until=Date.distantPast
    var allowActions=false
    var busy=false
    enum Intent: Equatable {case wait,stop,ignore,action(String,String),ask(String),clock}
    mutating func route(_ input:String,_ rules:[Rule],typed:Bool=false)->Intent {
        var q=clean(input)
        let name=q.split(separator:" ").first.map(String.init) ?? ""
        let named=["саймон","сайман"].contains(name)
        if named {q=String(q.dropFirst(name.count)).trimmingCharacters(in:.whitespaces)}
        if ["стоп","стоп пожалуйста","замолчи","остановись"].contains(q) {self=Gate();return .stop}
        if busy || !(typed || named || until>Date()) {return .ignore}
        if q.isEmpty {until=Date().addingTimeInterval(5);allowActions=true;return .wait}
        let canRun=typed || named || (allowActions && until>Date())
        allowActions=false
        busy=true
        if canRun, q.range(of:"^(открой|включи|запусти|покажи) (юту|ютю|ютуб|ютюб|ютьюб|ютуп|ютюп|ю туб|youtube)$",options:.regularExpression) != nil,
           !rules.contains(where:{$0.words.contains(q)}),let r=Rule.forSpeaker("WATCH",rules) {return .action(r.app,r.spoken())}
        if canRun,let rule=rules.first(where:{$0.enabled && $0.words.contains(q)}) { return .action(rule.app,rule.spoken()) }
        if ["время","который час","сколько времени","сколько сейчас времени"].contains(q) {return .clock}
        return .ask(typed && !named ? input:q)
    }
}
final class SpeechReader {
    let model:UnsafeMutableRawPointer
    let rec:UnsafeMutableRawPointer
    init?(){
        vosk_set_log_level(-1)
        guard let m=vosk_model_new(resources.appendingPathComponent("model").path) else {return nil}
        guard let r=vosk_recognizer_new(m,16000) else {vosk_model_free(m);return nil}
        model=m;rec=r
    }
    deinit {vosk_recognizer_free(rec);vosk_model_free(model)}
    func feed(_ bytes:Data)->String? {
        let result=bytes.withUnsafeBytes{vosk_recognizer_accept_waveform(rec,$0.bindMemory(to:CChar.self).baseAddress,Int32($0.count))}
        guard result>=0, let ptr=result==1 ? vosk_recognizer_result(rec):vosk_recognizer_partial_result(rec),
              let obj=try? JSONDecoder().decode([String:String].self,from:Data(String(cString:ptr).utf8)) else{return nil}
        if result==1 {return obj["text"]}
        if let t=obj["partial"],["стоп","саймон стоп"].contains(t){vosk_recognizer_reset(rec);return t}
        return nil
    }
}
final class Mic {
    let audio=AVAudioEngine()
    let worker=DispatchQueue(label:"Simon.Microphone")
    var installed=false
    func begin(_ reader:SpeechReader, callback:@escaping(String)->Void)throws {
        let input=audio.inputNode
        let fmt=input.outputFormat(forBus:0)
        guard fmt.sampleRate>0,fmt.channelCount>0,let dest=AVAudioFormat(commonFormat:.pcmFormatInt16,sampleRate:16000,channels:1,interleaved:false),let converter=AVAudioConverter(from:fmt,to:dest) else {throw CocoaError(.fileReadUnknown)}
        input.installTap(onBus:0,bufferSize:2048,format:fmt){[weak self] buffer,_ in
            guard let self,let out=AVAudioPCMBuffer(pcmFormat:dest,frameCapacity:AVAudioFrameCount(Double(buffer.frameLength)*16000/fmt.sampleRate+128)) else{return}
            var sent=false
            var err:NSError?
            _=converter.convert(to:out,error:&err){_,status in
                if sent {status.pointee = .noDataNow;return nil}
                sent=true;status.pointee = .haveData;return buffer
            }
            guard err==nil,let bytes=out.int16ChannelData?[0],out.frameLength>0 else{return}
            let data=Data(bytes:bytes,count:Int(out.frameLength)*2)
            self.worker.async{
                if let text=reader.feed(data),!text.isEmpty{DispatchQueue.main.async{callback(text)}}
            }
        }
        installed=true
        try audio.start()
    }
    func off(){audio.stop();if installed{audio.inputNode.removeTap(onBus:0);installed=false}}
}
let bridge = #"""
import sys,json,threading,os,signal
sys.path.insert(0,os.getcwd())
from engine import Model
m=Model()
cancel=threading.Event()
def close(*_):
    cancel.set()
    m.stop()
    raise SystemExit
signal.signal(signal.SIGTERM,close)
def ask(req,stop):
    try:
        result=m.reply(req["persona"],req["messages"],stop)
    except Exception:
        result="Не удалось получить ответ. Местные команды работают."
    if not stop.is_set():
        print(json.dumps([req["turn"],result]),flush=True)
try:
    for line in sys.stdin:
        req=json.loads(line)
        if "stop" in req:
            cancel.set()
            m.stop()
        else:
            cancel=threading.Event()
            threading.Thread(target=ask,args=(req,cancel),daemon=True).start()
finally:
    close()
"""#
final class LocalModel {
    var process:Process?
    var writer:FileHandle?
    var onMessage:((Int,String)->Void)?
    func send(_ obj:[String:Any])throws{
        if process?.isRunning != true {
            let p=Process(),input=Pipe(),output=Pipe()
            let interpreters=["/opt/homebrew/bin/python3","/usr/local/bin/python3","/usr/bin/python3"]
            guard let python=interpreters.first(where:FileManager.default.isExecutableFile(atPath:)) else {throw CocoaError(.fileNoSuchFile)}
            p.executableURL=URL(fileURLWithPath:python)
            p.currentDirectoryURL=resources
            p.arguments=["-I","-B","-u","-c",bridge]
            p.standardInput=input;p.standardOutput=output;p.standardError=FileHandle.nullDevice
            try p.run()
            process=p;writer=input.fileHandleForWriting
            DispatchQueue.global().async{[weak self] in
                var data=Data()
                while true {
                    let chunk=output.fileHandleForReading.availableData
                    if chunk.isEmpty {break}
                    data.append(chunk)
                    while let cut=data.firstIndex(of:10) {
                        let line=data.prefix(upTo:cut)
                        if let a=try? JSONSerialization.jsonObject(with:line) as? [Any],a.count==2,let t=a[0] as? Int,let s=a[1] as? String {
                            DispatchQueue.main.async{self?.onMessage?(t,s)}
                        }
                        data.removeSubrange(...cut)
                    }
                }
            }
        }
        var data=try JSONSerialization.data(withJSONObject:obj)
        data.append(10)
        try writer?.write(contentsOf:data)
    }
    func close(){try? writer?.close();writer=nil;process=nil}
}
func smoke(){
    var gate=Gate()
    let r=Rule.examples
    var short=Gate()
    precondition(short.route("Саймон открой юту",r) == .action(r[2].app,r[2].reply))
    var legacy=try! JSONSerialization.jsonObject(with:JSONEncoder().encode(r[0])) as! [String:Any]
    legacy.removeValue(forKey:"randomReply")
    var old=try! JSONDecoder().decode(Rule.self,from:JSONSerialization.data(withJSONObject:legacy))
    precondition(!old.usesRandom && old.reply==r[0].reply)
    old.reply="Моя фраза";old.randomReply=true
    var last=""
    for _ in 0..<80 {
        let reply=old.spoken()
        precondition(reply != last && reply != old.reply && reply.count<200)
        last=reply
    }
    old.randomReply=false
    precondition(old.spoken()=="Моя фраза")
    precondition(Rule.forSpeaker("RELAX",r)?.id==r[1].id)
    precondition(Rule.forSpeaker("WATCH",r)?.id==r[2].id)
    precondition(Rule.forSpeaker("MONEY",r)?.id==r[0].id)
    precondition(Rule.forSpeaker("MATH",r)?.id==r[3].id)
    precondition(Rule.forSpeaker("OTHER",r)==nil)
    var muted=r;muted[1].enabled=false
    precondition(Rule.forSpeaker("RELAX",muted)==nil)
    muted[1].enabled=true;muted[1].app="Калькулятор"
    precondition(Rule.forSpeaker("RELAX",muted)==nil)
    precondition(Rule.validReply("Ёжик!"))
    precondition(!Rule.validReply("  ") && !Rule.validReply(String(repeating:"э",count:200)))
    precondition(gate.route("пора считать деньги",r) == .ignore)
    precondition(gate.route("Саймон, пора считать деньги!",r) == .action(r[0].app,r[0].reply))
    precondition(gate.route("стоп",r) == .stop)
    precondition(gate.route("продолжай",r) == .ignore)
    precondition(gate.route("саймон",r) == .wait)
    guard case let .action(app,spoken)=gate.route("пора деградировать",r),app==r[1].app,!spoken.isEmpty else {fatalError("reply missing")}
    precondition(gate.route("стоп",r) == .stop)
    precondition(gate.route("саймон ютуб",r) == .action(r[2].app,r[2].reply))
    _=gate.route("стоп",r)
    precondition(gate.route("саймон расскажи про ютуб",r) == .ask("расскажи про ютуб"))
    guard let speech=SpeechReader() else {fatalError("Missing model")}
    if CommandLine.arguments.contains("--audio") {
        for (idx,expected) in ["саймон пора считать деньги","саймон пора деградировать","стоп","саймон открой ютуб","сегодня отличная погода"].enumerated() {
            let raw=try! Data(contentsOf:URL(fileURLWithPath:"phrase\(idx+1).raw"))
            var heard=[String]()
            for offset in stride(from:0,to:raw.count,by:1280) {
                if let value=speech.feed(raw.subdata(in:offset..<min(offset+1280,raw.count))),!value.isEmpty{heard.append(value)}
            }
            FileHandle.standardError.write(Data((String(describing:heard)+"\n").utf8))
            precondition(heard.contains(expected))
            vosk_recognizer_reset(speech.rec)
        }
    }
    print("OK: calculator, youtube, aliases, exact match, stop, reactivation, Vosk")
}

final class Studio:ObservableObject {
    @Published var rules=Rule.examples
    @Published var query=""
    @Published var last=""
    @Published var result=""
    @Published var listening=false
    @Published var starting=false
    @Published var status="Микрофон выключен"
    @Published var working=false
    @Published var voice=true
    @Published var persona="Ты Саймон, робот в коробке. Отвечай коротко по-русски, с доброй иронией. Не используй разметку."
    var gate=Gate()
    var turn=0
    var micID=0
    var mic:Mic?
    var history=[[String:String]]()
    var player:Process?
    let model=LocalModel()
    let link=Link()
    @Published var linkState="Колонка отключена"
    func station(){
        link.onStatus={ [weak self] label in self?.linkState=label }
        link.selectReply={ [weak self] verb in
            guard let self,let rule=Rule.forSpeaker(verb,self.rules) else{return nil}
            return {rule.spoken()}
        }
        link.onSuccess={ [weak self] verb,reply in
            guard let self,!self.working else{return}
            let youtube=["youtube","WATCH","RELAX"].contains(verb)
            let phrase=Rule.speaker[verb]?.1.first ?? (youtube ? "открой ютуб":"пора считать деньги")
            self.last="Саймон, "+phrase
            self.result=reply ?? (youtube ? "Ссылка на YouTube передана браузеру":"Калькулятор открыт на Mac")
        }
        link.disconnect()
    }
    func toggleLink(){
        if link.enabled {link.disconnect();return}
        let prompt=NSAlert()
        prompt.messageText="Подключить свой сервер?"
        prompt.informativeText="Нужен настроенный SSH-профиль simon-studio. Сервер сможет открывать YouTube и Калькулятор и получит выбранную реплику для озвучки. Отключить связь можно здесь же."
        prompt.addButton(withTitle:"Подключить")
        prompt.addButton(withTitle:"Отмена")
        if prompt.runModal() == .alertFirstButtonReturn {link.enabled=true;link.connect()}

    }
    init(){
        if let data=UserDefaults.standard.data(forKey:"rules"),let value=try? JSONDecoder().decode([Rule].self,from:data){rules=value}
        if let value=UserDefaults.standard.string(forKey:"persona"){persona=value}
        model.onMessage={[weak self] id,reply in
            guard let self,self.turn==id,self.working else{return}
            self.history.append(["role":"assistant","content":reply])
            self.history=Array(self.history.suffix(4))
            self.respond(reply)
        }
    }
    func save(){
        UserDefaults.standard.set(try? JSONEncoder().encode(rules),forKey:"rules")
        UserDefaults.standard.set(persona,forKey:"persona")
    }
    func standby(){status=listening ? "Жду «Саймон»":"Микрофон выключен"}
    func toggle(){
        micID+=1
        let token=micID
        if listening || starting {mic?.off();mic=nil;listening=false;starting=false;stop();return}
        starting=true;status="Подключаю микрофон…"
        AVCaptureDevice.requestAccess(for:.audio){[weak self] ok in
            DispatchQueue.global(qos:.userInitiated).async{
                let reader=ok ? SpeechReader():nil
                DispatchQueue.main.async{[weak self] in
                    guard let self,self.micID==token else{return}
                    self.starting=false
                    guard ok,let reader else {self.status=ok ? "Не удалось открыть Vosk":"Разреши микрофон в настройках macOS";return}
                    let mic=Mic()
                    do {
                        try mic.begin(reader){[weak self] phrase in
                            if self?.micID==token{self?.hear(phrase)}
                        }
                        self.mic=mic;self.listening=true;self.standby()
                    } catch {mic.off();self.status="Проверь устройство ввода Mac"}
                }
            }
        }
    }
    func stop(){
        turn+=1
        if player?.isRunning==true {player?.terminate()}
        player=nil
        if working && model.process?.isRunning==true {try? model.send(["stop":true])}
        working=false;gate=Gate();history=[];standby()
    }
    func shutdown(){link.disconnect();micID+=1;mic?.off();stop();model.close()}
    func finish(){working=false;gate.busy=false;gate.until=Date().addingTimeInterval(5);standby()}
    func respond(_ text:String){
        result=text
        guard voice else {finish();return}
        status="Саймон говорит"
        let proc=Process(),pipe=Pipe(),stamp=turn
        proc.executableURL=URL(fileURLWithPath:"/usr/bin/say")
        proc.arguments=["-v","Milena","-r","183"]
        proc.standardInput=pipe
        proc.terminationHandler={ [weak self] _ in DispatchQueue.main.async{
            if let self,self.turn==stamp{self.player=nil;self.finish()}
        }}
        do {
            try proc.run();player=proc
            try pipe.fileHandleForWriting.write(contentsOf:Data((text+"\n").utf8))
            try pipe.fileHandleForWriting.close()
        }catch{finish();status="Проверь голос macOS"}
    }
    func hear(_ input:String,typed:Bool=false){
        guard !clean(input).isEmpty else{return}
        let expired=gate.until<Date()
        let intent=gate.route(input,rules,typed:typed)
        switch intent{
        case .ignore:return
        case .stop:stop();return
        case .wait:
            if expired {history=[]}
            status="Слушаю команду…"
            DispatchQueue.main.asyncAfter(deadline:.now()+5.1){[weak self] in
                guard let self,!self.working,self.gate.until<Date() else{return}
                self.standby()
            }
            return
        default:break
        }
        if expired{history=[]}
        turn+=1;working=true;last=input;result="";status="Готовлю ответ…"
        let stamp=turn
        switch intent{
        case let .action(app,reply):
            let url=app=="YouTube" ? URL(string:"https://www.youtube.com/")! : URL(fileURLWithPath:"/System/Applications/Calculator.app")
            if app=="Калькулятор" {
                let config=NSWorkspace.OpenConfiguration()
                config.activates=true
                NSWorkspace.shared.openApplication(at:url,configuration:config){[weak self] _,error in DispatchQueue.main.async{
                    if let self,self.turn==stamp {self.respond(error==nil ? reply:"Не могу открыть калькулятор.")}
                }}
            } else if app=="YouTube" {respond(NSWorkspace.shared.open(url) ? reply:"Не удалось открыть Ютуб.")}
            else {respond("Проверь действие.")}
        case .clock:
            let fmt=DateFormatter();fmt.dateFormat="HH:mm";respond("Сейчас "+fmt.string(from:Date())+".")
        case let .ask(text):
            history.append(["role":"user","content":String(text.prefix(500))])
            do {try model.send(["turn":stamp,"persona":persona,"messages":history])}
            catch {history=[];respond("Модель не запустилась.")}
            DispatchQueue.main.asyncAfter(deadline:.now()+75){[weak self] in
                if let self,self.turn==stamp,self.working,self.result.isEmpty{self.stop();self.result="Модель не успела ответить."}
            }
        default:break
        }
    }
}
struct Mark:View {
    var body:some View{
        HStack(spacing:3){ForEach([7,17,25,14,8].indices,id:\.self){i in Capsule().fill(ink).frame(width:3,height:CGFloat([7,17,25,14,8][i]))}}
            .frame(width:44,height:44).background(mint,in:RoundedRectangle(cornerRadius:13))
    }
}
struct Editor:View {
    @ObservedObject var app:Studio
    @State var item:Rule
    @Environment(\.dismiss) var dismiss
    var valid:Bool{
        let others=app.rules.filter{$0.id != item.id}.flatMap{$0.words}
        return item.words.allSatisfy{!$0.isEmpty && !others.contains($0) && !$0.hasPrefix("саймон") && !["стоп","замолчи","остановись"].contains($0)}
            && (item.usesRandom || Rule.validReply(item.reply)) && item.phrase.count<=150
    }
    var body:some View {
        VStack(alignment:.leading,spacing:16){
            Text("Голосовая команда").font(.title.bold())
            Text("Фразы через запятую, без имени").foregroundStyle(sub)
            TextField("Например, пора считать деньги",text:$item.phrase)
            Picker("Открыть",selection:$item.app) {Text("Калькулятор").tag("Калькулятор");Text("YouTube").tag("YouTube")}.pickerStyle(.segmented)
            Text("Ответ Саймона").foregroundStyle(sub)
            Picker("Режим ответа",selection:Binding(get:{item.usesRandom},set:{item.randomReply=$0})){
                Text("Своя фраза").tag(false)
                Text("Случайная").tag(true)
            }.labelsHidden().pickerStyle(.segmented)
            if item.usesRandom {
                Text(item.app=="YouTube" ? "«Ютуб открыт. Один ролик, да? Я запомнил.»":"«Калькулятор открыт. Думаю, пальцев бы хватило.»")
                    .font(.body).fixedSize(horizontal:false,vertical:true)
                Text("Саймон выбирает шутку без повторов подряд.").foregroundStyle(sub)
            } else {
                TextField("Что сказать?",text:$item.reply,axis:.vertical).lineLimit(2...4)
                Text("\(Rule.normalized(item.reply).unicodeScalars.count) из 199 символов").font(.caption).foregroundStyle(sub)
            }
            Label(item.linked ? "Из колонки реплика прозвучит после запуска на Mac.":"Эта фраза работает только в Studio на Mac.",systemImage:item.linked ? "hifispeaker.fill":"laptopcomputer")
                .font(.callout).foregroundStyle(sub).fixedSize(horizontal:false,vertical:true)
            Toggle("Команда включена",isOn:$item.enabled)
            if !valid{Text("Нужны уникальная фраза и короткий ответ.").foregroundStyle(sub)}
            HStack{
                Button("Отмена"){dismiss()}.keyboardShortcut(.cancelAction)
                Spacer()
                Button("Сохранить"){
                    if let i=app.rules.firstIndex(where:{$0.id==item.id}){app.rules[i]=item}else{app.rules.append(item)}
                    app.save();dismiss()
                }.keyboardShortcut(.defaultAction).disabled(!valid)
            }
        }.padding(26).frame(width:480).background(ink).preferredColorScheme(.dark)
    }
}
struct Main:View{
    @ObservedObject var app:Studio
    @State var edit:Rule?
    @State var character=false
    var body:some View {
        VStack(spacing:18){
            HStack(spacing:12){
                Mark()
                VStack(alignment:.leading,spacing:3){
                    Text("Simon Studio").font(.system(size:23,weight:.bold))
                    Text("macOS   /   Alpha 2").font(.system(size:12)).foregroundStyle(sub)
                }
                Spacer()
                Button{character=true}label:{Image(systemName:"slider.horizontal.3").font(.title3).frame(width:34,height:34)}.help("Характер и голос")
                Button{if !app.working {app.last="";app.result=""};app.stop()}label:{Label("Стоп",systemImage:"stop.fill").font(.system(size:14,weight:.semibold)).padding(.horizontal,12).frame(height:36).background(panel,in:Capsule())}.keyboardShortcut(.escape,modifiers:[])
            }
            VStack(alignment:.leading,spacing:15){
                HStack{
                    Circle().fill(app.listening ? mint:sub).frame(width:8,height:8)
                    Text(app.status).foregroundStyle(app.listening ? mint:sub).font(.system(size:14,weight:.medium))
                    Spacer()
                    Button{app.toggle()}label:{
                        Label(app.starting ? "Отменить":app.listening ? "Выключить":"Включить микрофон",systemImage:app.listening ? "mic.slash.fill":"mic.fill")
                            .font(.system(size:14,weight:.semibold)).foregroundStyle(ink).padding(.horizontal,15).frame(height:37).background(mint,in:Capsule())
                    }
                }
                Text(app.last.isEmpty ? "Саймон, "+(app.rules.first(where:{$0.enabled})?.words.first ?? "который час"):app.last).font(.system(size:26,weight:.semibold,design:.rounded)).lineLimit(2).minimumScaleFactor(0.65).textSelection(.enabled)
                ScrollView{
                    Text(app.last.isEmpty ? "Включи микрофон и произнеси команду или напиши её ниже.":app.result.isEmpty ? (app.working ? "Думаю…":"Остановлено"):app.result)
                        .font(.system(size:17)).foregroundStyle(app.last.isEmpty ? sub:mint).frame(maxWidth:.infinity,alignment:.leading).textSelection(.enabled)
                }.frame(height:58)
                HStack{
                    TextField("Команда или вопрос",text:$app.query).textFieldStyle(.plain).font(.system(size:16)).onSubmit(send)
                    Button(action:send){Image(systemName:"arrow.up.circle.fill").font(.system(size:26)).foregroundStyle(mint)}
                }.padding(.horizontal,13).frame(height:44).background(ink,in:RoundedRectangle(cornerRadius:12))
            }.padding(19).background(panel,in:RoundedRectangle(cornerRadius:21))
            HStack{ Text("Команды").font(.system(size:19,weight:.semibold));Spacer()
                Button{edit=Rule(phrase:"",app:"Калькулятор",reply:"Открываю.")}label:{Label("Добавить",systemImage:"plus").foregroundStyle(mint)}
            }
            ScrollView{
                VStack(spacing:9){
                    ForEach(app.rules){r in
                        Button{edit=r}label:{
                            HStack(spacing:12){
                                Image(systemName:r.app=="YouTube" ? "play.rectangle.fill":"plus.forwardslash.minus").font(.system(size:18,weight:.medium)).frame(width:33,height:32).foregroundStyle(r.app=="YouTube" ? Color(red:1,green:0.48,blue:0.48):mint)
                                VStack(alignment:.leading,spacing:3){
                                    Text("Саймон, "+(r.words.first ?? "")).font(.system(size:16,weight:.medium)).lineLimit(1)
                                    Text(r.enabled ? r.app + (r.usesRandom ? " · Случайная реплика":""):"Выключено").font(.system(size:13)).foregroundStyle(sub)
                                }
                                Spacer()
                                Image(systemName:"pencil").font(.system(size:15)).foregroundStyle(sub)
                            }.padding(.horizontal,13).frame(height:56).background(panel,in:RoundedRectangle(cornerRadius:14)).contentShape(Rectangle())
                        }
                    }
                }
            }
            HStack{Image(systemName:"laptopcomputer");Text("На этом Mac");Spacer(); Button(action:app.toggleLink){Label(app.linkState,systemImage:"hifispeaker.fill").foregroundStyle(app.linkState=="Колонка на связи" ? mint:sub)}.help("Подключение к своему SSH-профилю simon-studio для Калькулятора и YouTube")}.foregroundStyle(sub).font(.system(size:12))
        }.buttonStyle(.plain).padding(.horizontal,24).padding(.vertical,20).frame(minWidth:495,idealWidth:555,minHeight:620,idealHeight:745)
        .background(ink.ignoresSafeArea()).preferredColorScheme(.dark).tint(mint)
        .sheet(item:$edit){r in Editor(app:app,item:r)}
        .sheet(isPresented:$character){
            VStack(alignment:.leading,spacing:18){
                Text("Характер и голос").font(.title.bold())
                Text("Как Саймону отвечать на свободные вопросы").foregroundStyle(sub)
                TextEditor(text:$app.persona).font(.body).frame(height:115)
                Toggle("Озвучивать ответы голосом macOS",isOn:$app.voice)
                Button("Готово"){app.save();character=false}.keyboardShortcut(.defaultAction)
            }.padding(24).frame(width:450).background(ink).preferredColorScheme(.dark)
        }
    }
    func send(){
        if !app.working || clean(app.query)=="стоп" {
            let s=app.query;app.query="";app.hear(s,typed:true)
        }
    }
}
final class Delegate:NSObject,NSApplicationDelegate{
    let studio=Studio()
    var window:NSWindow!
    func applicationDidFinishLaunching(_ n:Notification){
        if !CommandLine.arguments.contains("--preview") && !CommandLine.arguments.contains("--calculator"){studio.station()}
        let content=NSHostingView(rootView:Main(app:studio))
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:555,height:740),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title="Simon Studio";window.appearance=NSAppearance(named:.darkAqua)
        window.isReleasedWhenClosed=false
        window.contentView=content
        window.center()
        let menu=NSMenu()
        for (name,items) in [("Simon Studio",[("Завершить",#selector(NSApplication.terminate(_:)),"q")]),("Правка",[("Копировать",#selector(NSText.copy(_:)),"c"),("Вставить",#selector(NSText.paste(_:)),"v"),("Выделить всё",#selector(NSText.selectAll(_:)),"a"),("Вырезать",#selector(NSText.cut(_:)),"x")])]{
            let item=menu.addItem(withTitle:name,action:nil,keyEquivalent:"")
            let sub=NSMenu(title:name);item.submenu=sub
            for (title,selector,key) in items{sub.addItem(withTitle:title,action:selector,keyEquivalent:key)}
        }
        NSApp.mainMenu=menu
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        if CommandLine.arguments.contains("--calculator") {
            studio.voice=false
            studio.hear("Саймон, пора считать деньги")
            DispatchQueue.main.asyncAfter(deadline:.now()+3) {
                let ok=self.studio.result==Rule.examples[0].reply && NSRunningApplication.runningApplications(withBundleIdentifier:"com.apple.calculator").count>0
                print(ok ? "Calculator launched":"Calculator check failed")
                exit(ok ? 0:1)
            }
        }
        if CommandLine.arguments.contains("--preview") {
            DispatchQueue.main.asyncAfter(deadline:.now()+0.7) {
                let r=content.bounds
                guard let bitmap=content.bitmapImageRepForCachingDisplay(in:r) else{exit(3)}
                content.cacheDisplay(in:r,to:bitmap)
                try! bitmap.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:"studio-window.png"))
                NSApp.terminate(nil)
            }
        }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationWillTerminate(_ n:Notification){studio.shutdown()}
}
@main struct Entry{
    static func main(){
        if CommandLine.arguments.contains("--check"){smoke();return}
        if CommandLine.arguments.contains("--model"){
            let m=LocalModel()
            m.onMessage={_,s in print(s);m.close();exit(s.contains("четыре") || s.contains("4") ? 0:1)}
            try! m.send(["persona":"Ответь только цифрой.","messages":[["role":"user","content":"Сколько будет 2+2?"]],"turn":1])
            RunLoop.main.run(until:Date().addingTimeInterval(45));m.close();exit(2)
        }
        let app=NSApplication.shared
        let d=Delegate()
        app.setActivationPolicy(.regular);app.delegate=d
        withExtendedLifetime(d){app.run()}
    }
}
