import Foundation
import AppKit

struct Handshake {
    static let variants=["WATCH","RELAX","MONEY","MATH"]
    static func launch(_ value:String)->(String,String)? {
        let parts=value.components(separatedBy:" ")
        guard parts.count==2,variants.contains(parts[0]) else{return nil}
        return (parts[0],parts[1])
    }
    static func confirmation(_ id:String,_ ok:Bool,_ reply:String?)->String {
        guard ok else{return "FAIL "+id+"\n"}
        let extra=reply.map{" "+Data($0.utf8).base64EncodedString()} ?? ""
        return "DONE "+id+extra+"\n"
    }
    var ready=false
    var pending=""
    var until=Date.distantPast
    mutating func step(_ line:String,_ now:Date)->String {
        if line=="READY studio",!ready {ready=true;return "online"}
        guard ready,line.utf8.count<64 else{pending="";return "reject"}
        let parts=line.split(separator:" ",omittingEmptySubsequences:false)
        if parts.count != 2 || parts[1].count != 32 || !parts[1].allSatisfy({$0.isHexDigit && $0.isASCII}) {pending="";return "reject"}
        let id=String(parts[1])
        if parts[0]=="CHECK" {pending=id;until=now.addingTimeInterval(1.35);return "OK "+id}
        if Self.variants.contains(String(parts[0])),pending==id,now<until,until.timeIntervalSince(now)<=1.36 {pending="";return line}
        pending="";return "reject"
    }
}
final class Link {
    var ssh:Process?
    var epoch=0
    var onStatus:((String)->Void)?
    var selectReply:((String)->(()->String)?)?
    var onSuccess:((String,String?)->Void)?
    var enabled=true
    var failures=0
    func disconnect(){
        epoch+=1;enabled=false;failures=0
        if ssh?.isRunning==true {ssh?.terminate()}
        ssh=nil;onStatus?("Колонка отключена")
    }
    func connect(){
        guard enabled,ssh==nil else{return}
        epoch+=1
        let stamp=epoch
        let p=Process(), input=Pipe(), output=Pipe()
        p.executableURL=URL(fileURLWithPath:"/usr/bin/ssh")
        p.arguments=["-T","-o","StrictHostKeyChecking=yes","-o","BatchMode=yes","-o","ForwardAgent=no","-o","ClearAllForwardings=yes","-o","ConnectTimeout=7","-o","ServerAliveInterval=8","-o","ServerAliveCountMax=2","simon-studio","/usr/bin/python3 -I -B .local/share/simon-installer/app/installer/studio_link.py"]
        p.standardInput=input;p.standardOutput=output;p.standardError=FileHandle.nullDevice
        onStatus?("Подключаю колонку…")
        do {try p.run()}catch{onStatus?("Нет подключения");return}
        ssh=p
        DispatchQueue.global().async{[weak self] in
            var packet=Data()
            var hs=Handshake()
            let writer=input.fileHandleForWriting
            loop:while true {
                let bytes=output.fileHandleForReading.availableData
                if bytes.isEmpty {break}
                packet.append(bytes)
                if packet.count>512{break}
                while let e=packet.firstIndex(of:10) {
                    guard let line=String(data:packet.prefix(upTo:e),encoding:.ascii) else{break loop}
                    packet.removeSubrange(...e)
                    let result=hs.step(line,Date())
                    if result=="reject" {break loop}
                    if result=="online" {
                        DispatchQueue.main.async { [weak self] in
                            guard let self,self.epoch==stamp else{return}
                            self.failures=0;self.onStatus?("Колонка на связи")
                        }
}else if let request=Handshake.launch(result){
                        let (verb,id)=request
                        let deadline=hs.until
                        DispatchQueue.main.async { [weak self] in
                            guard let self,self.epoch==stamp,self.enabled,p.isRunning,Date()<deadline else{return}
                            let response=self.selectReply?(verb)
                            func finish(_ ok:Bool){
                                guard self.epoch==stamp,self.enabled,p.isRunning else{return}
                                let reply=ok ? response?():nil
                                let ack=Handshake.confirmation(id,ok,reply)
                                do {try writer.write(contentsOf:Data(ack.utf8))}catch{return}
                                if ok {self.onSuccess?(verb,reply)}
                            }
                            guard response != nil else{finish(false);return}
                            if ["youtube","WATCH","RELAX"].contains(verb) {
                                finish(NSWorkspace.shared.open(URL(string:"https://www.youtube.com/")!))
                                return
                            }
                            guard ["open","MONEY","MATH"].contains(verb) else{finish(false);return}
                            let url=URL(fileURLWithPath:"/System/Applications/Calculator.app")
                            NSWorkspace.shared.openApplication(at:url,configuration:NSWorkspace.OpenConfiguration()){ app,error in
                                let ok=error==nil && app?.bundleIdentifier=="com.apple.calculator" && app?.isTerminated==false
                                DispatchQueue.main.async{finish(ok)}
                            }
                        }
                    }else{
                        do {try writer.write(contentsOf:Data((result+"\n").utf8))}catch{break loop}
                    }
                }
            }
            try? writer.close()
            if p.isRunning{p.terminate()}
            DispatchQueue.main.async { [weak self] in
                guard let self,self.epoch==stamp,self.enabled else{return}
                self.ssh=nil;self.failures+=1
                if self.failures>=3 {self.enabled=false;self.onStatus?("Проверь SSH · повторить");return}
                self.onStatus?("Переподключение…")
                DispatchQueue.main.asyncAfter(deadline:.now()+Double(min(30,self.failures*3))){[weak self] in
                    if self?.epoch==stamp{self?.connect()}
                }
            }
        }
    }
}
