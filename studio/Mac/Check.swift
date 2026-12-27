import Foundation
@main struct Check {
 static func main(){
   let id=String(repeating:"e",count:32),date=Date()
   var h=Handshake()
   precondition(h.step("CHECK "+id,date)=="reject")
   precondition(h.step("READY win",date)=="reject")
   precondition(h.step("READY studio",date)=="online")
   precondition(h.step("CALC "+id,date)=="reject")
   precondition(h.step("CHECK "+id,date)=="OK "+id)
   precondition(h.step("CALC "+id,date.addingTimeInterval(2))=="reject")
   precondition(h.step("CHECK "+id,date)=="OK "+id)
   precondition(h.step("CALC "+id,date)=="reject")
   precondition(h.step("CALC "+id,date)=="reject")
   precondition(h.step("RUN /bin/echo",date)=="reject")
   precondition(h.step("YOUTUBE "+id,date)=="reject")
   precondition(h.step("CHECK "+id,date)=="OK "+id)
   precondition(h.step("YOUTUBE "+id+" extra",date)=="reject")
   precondition(h.step("YOUTUBE "+id,date.addingTimeInterval(2))=="reject")
   precondition(h.step("CHECK "+id,date)=="OK "+id)
   precondition(h.step("YOUTUBE "+id,date)=="reject")
   precondition(h.step("CALC "+id,date)=="reject")
   precondition(h.step("YOUTUBE "+id,date)=="reject")
   for verb in ["WATCH","RELAX","MONEY","MATH"] {
      precondition(h.step(verb+" "+id,date)=="reject")
      precondition(h.step("CHECK "+id,date)=="OK "+id)
      precondition(h.step(verb+" "+id,date)==verb+" "+id)
      precondition(h.step(verb+" "+id,date)=="reject")
   }
   print("Handshake checks passed")
 }
}
