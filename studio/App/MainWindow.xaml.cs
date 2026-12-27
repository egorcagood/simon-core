using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Media;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Win32;

namespace Studio;
public partial class MainWindow:Window
{
    static readonly string Config=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SimonStudio","settings.json");
    readonly ObservableCollection<Step> draft=[];
    readonly Dialogue dialogue=new();
    readonly List<(string q,string a)> history=[];
    readonly Speaker speaker=new();
    readonly Brain brain=new(Path.Combine(AppContext.BaseDirectory,"engine","llama-server.exe"),Path.Combine(AppContext.BaseDirectory,"engine","qwen.gguf"));
    Profile profile=Profile.Fresh();
    CancellationTokenSource? mic,turn;
    string editor="";
    bool busy,closing;
    int version,editorSerial;
    double guard;
    static double Now=>Environment.TickCount64/1000.0;
    public MainWindow(){
        InitializeComponent();
        Height=Math.Max(MinHeight,Math.Min(Height,SystemParameters.WorkArea.Height-16));
        Width=Math.Max(MinWidth,Math.Min(Width,SystemParameters.WorkArea.Width-16));
        try{ profile=Store.Load(Config); }
        catch{
            MessageBox.Show("Не удалось прочитать настройки. Файл оставлен без изменений. Проверьте settings.json в папке SimonStudio внутри LocalAppData.");
            Application.Current.Shutdown();return;
        }
        StepsList.ItemsSource=draft;
        Character.ItemsSource=new[]{"С иронией","Дружелюбный","Спокойный и деловой","Кратко и по делу"};
        Character.SelectedItem=profile.Style;
        Instructions.Text=profile.Instructions;
        Voices.ItemsSource=new[]{"Автоматически","Без голоса"}.Concat(speaker.Names).ToArray();
        Voices.SelectedItem=profile.Voice;
        if(Voices.SelectedIndex<0)Voices.SelectedIndex=0;
        if(speaker.Names.Count==0)Status.Text="Нет голоса Windows. Ответы доступны в разделе «Диалог».";
        Nav.SelectedIndex=0;
        Refresh(0);
        Bubble("Саймон","Привет! Я робот в коробке. Спроси, который час, или задай вопрос. Интернет для разговора мне не нужен.");
        Closed+=(_,_)=>{closing=true;DisconnectLink();mic?.Cancel();Stop();brain.Dispose();};
    }
    void Navigate(object sender,SelectionChangedEventArgs e){
        if(PageTitle is null||Commands is null||Audio is null)return;
        int i=Nav.SelectedIndex;
        if(i<0)return;
        PageTitle.Text=((ListBoxItem)Nav.SelectedItem).Content.ToString();
        FrameworkElement[] pages=[Commands,Chat,Personality,Audio];
        for(int n=0;n<pages.Length;n++)pages[n].Visibility=n==i?Visibility.Visible:Visibility.Collapsed;
        if(i==1)ChatScroll.ScrollToEnd();
    }
    void ShowError(string msg){Status.Text=msg;SystemSounds.Exclamation.Play();}
    void Refresh(int select){
        Library.ItemsSource=profile.Rules;
        if(select>=0&&select<profile.Rules.Length)Library.SelectedIndex=select;
        else LoadDraft(null);
    }
    void LoadDraft(Rule? rule){
        ++editorSerial;
        StepEditor.Visibility=Visibility.Collapsed;
        EnabledBox.IsChecked=rule?.Enabled??true;
        Phrases.Text=rule==null?"":string.Join(", ",rule.Phrases);
        Reply.Text=rule?.Reply??"";
        ShuffleBox.IsChecked=rule?.Shuffle??false;
        draft.Clear();
        if(rule!=null)foreach(var item in rule.Steps)draft.Add(item);
        StepsList.SelectedIndex=draft.Count-1;
    }
    void SelectRule(object o,SelectionChangedEventArgs e){if(Library.SelectedItem is Rule rule)LoadDraft(rule);}
    void NewRule(object o,RoutedEventArgs e){Library.SelectedIndex=-1;LoadDraft(null);Phrases.Focus();}
    Rule Current()=>new(Phrases.Text.Split([',',';','\n'],StringSplitOptions.RemoveEmptyEntries|StringSplitOptions.TrimEntries)
        .Select(x=>System.Text.RegularExpressions.Regex.Replace(x,@"^(саймон|сайман|simon)\s+", "",System.Text.RegularExpressions.RegexOptions.IgnoreCase)).ToArray(),
        draft.ToArray(), Reply.Text.Trim(),EnabledBox.IsChecked==true,ShuffleBox.IsChecked==true);
    bool Save(Profile cfg){
        try{Store.Save(Config,cfg);profile=cfg;Status.Text="Сохранено на этом компьютере.";return true;}
        catch(ArgumentException ex){ShowError(ex.Message);}
        catch{ShowError("Не удалось сохранить. Проверьте доступ к локальной папке настроек.");}
        return false;
    }
    void SaveRule(object o,RoutedEventArgs e){
        if(StepEditor.IsVisible){ShowError("Сначала добавьте действие или закройте его редактор.");return;}
        var list=profile.Rules.ToList();int index=Library.SelectedIndex;
        if(index<0){index=list.Count;list.Add(Current());}else list[index]=Current();
        if(Save(profile with{Rules=list.ToArray()}))Refresh(index);
    }
    void DeleteRule(object o,RoutedEventArgs e){
        int i=Library.SelectedIndex;
        if(i<0){LoadDraft(null);return;}
        if(MessageBox.Show("Удалить команду «"+profile.Rules[i].Title+"»?","Simon Studio",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
        var list=profile.Rules.ToList();list.RemoveAt(i);
        if(Save(profile with{Rules=list.ToArray()}))Refresh(Math.Min(i,list.Count-1));
    }
    void Move(int delta){
        int i=StepsList.SelectedIndex;
        if(i>=0&&i+delta>=0&&i+delta<draft.Count){draft.Move(i,i+delta);StepsList.SelectedIndex=i+delta;}
    }
    void MoveUp(object o,RoutedEventArgs e)=>Move(-1);
    void MoveDown(object o,RoutedEventArgs e)=>Move(1);
    void RemoveStep(object o,RoutedEventArgs e){if(StepsList.SelectedIndex>=0)draft.RemoveAt(StepsList.SelectedIndex);}
    void Add(Step item){
        try{
            Rules.ValidateStep(item);
            if(draft.Count>=6)throw new ArgumentException("До шести действий на команду.");
            draft.Add(item);StepsList.SelectedIndex=draft.Count-1;StepsList.ScrollIntoView(item);
            ++editorSerial;StepEditor.Visibility=Visibility.Collapsed;
            Status.Text="Действие добавлено. Сохраните команду.";
        }catch(ArgumentException ex){ShowError(ex.Message);}
    }
    void Editor(string kind,string title,string value){
        ++editorSerial;
        editor=kind;EditorTitle.Text=title;Target.Text=value;StepEditor.Visibility=Visibility.Visible;
        GamePanel.Visibility=kind=="steam"?Visibility.Visible:Visibility.Collapsed;
        Target.MaxLength=kind=="steam"?200:1400;
        Target.Focus();Target.CaretIndex=Target.Text.Length;StepEditor.BringIntoView();
    }
    void AddSite(object o,RoutedEventArgs e)=>Editor("web","Адрес сайта, начиная с https://","https://");
    void AddVolume(object o,RoutedEventArgs e)=>Editor("volume","Громкость компьютера в процентах, от 0 до 100","20");
    void CloseEditor(object o,RoutedEventArgs e){++editorSerial;StepEditor.Visibility=Visibility.Collapsed;}
    void AddApp(object o,RoutedEventArgs e){
        var picker=new OpenFileDialog{Title="Выберите доверенную программу без аргументов",Filter="Программа Windows (*.exe)|*.exe",CheckFileExists=true};
        if(picker.ShowDialog()==true)Add(new Step("app",picker.FileName,Path.GetFileNameWithoutExtension(picker.FileName)));
    }
    async void AddSteam(object o,RoutedEventArgs e){
        Editor("steam","Выберите игру из списка или опишите её. Например, «запусти контру».","");
        int request=editorSerial;
        Games.ItemsSource=null;FindButton.IsEnabled=false;Status.Text="Ищу установленные игры в библиотеках Steam…";
        try{
            var games=await Task.Run(Platform.Games);
            if(request!=editorSerial)return;
            Games.ItemsSource=games;
            FindButton.IsEnabled=games.Count>0;
            Status.Text=games.Count==0?"Не нашёл игр. Проверьте установку Steam или выберите файл игры.":"Найдено игр в Steam · "+games.Count;
        }catch{ShowError("Не удалось прочитать список игр Steam.");}
    }
    void Append(object o,RoutedEventArgs e){
        string value=Target.Text.Trim();
        if(editor=="steam"){
            if(Games.SelectedItem is Step game)Add(game);else ShowError("Сначала выберите игру.");
        }else Add(new(editor,value,editor=="web"?"Сайт":"Громкость"));
    }
    async void FindGame(object o,RoutedEventArgs e){
        if(Games.ItemsSource is not List<Step> games||Target.Text.Trim().Length==0){ShowError("Введите описание игры.");return;}
        if(busy){ShowError("Сначала остановите текущий ответ.");return;}
        var query=Target.Text.Trim();int request=editorSerial;
        var found=Steam.Suggest(query,games);
        Games.SelectedIndex=-1;
        if(found==null){
            var active=Begin();
            try{
                Status.Text="Локальная модель выбирает из первых 70 игр…";
                found=await brain.Suggest(query,games,active.Token);
                active.Token.ThrowIfCancellationRequested();
            }catch(OperationCanceledException){return;}
            catch{ShowError("Подбор недоступен. Игру можно выбрать вручную.");return;}
            finally{End(active);}
        }
        if(request!=editorSerial||Target.Text.Trim()!=query)return;
        Games.SelectedItem=found;
        Status.Text=found==null?"Уточните название или выберите игру из списка.":"Предлагаю "+found.Label+". Проверьте и нажмите «Добавить».";
    }
    void SavePersonality(object o,RoutedEventArgs e){
        if(Save(profile with {Style=Character.SelectedItem as string??"С иронией",Instructions=Instructions.Text.Trim()}))history.Clear();
    }
    void SaveVoice(object o,RoutedEventArgs e)=>Save(profile with{Voice=(string)Voices.SelectedItem});
    void OpenSound(object o,RoutedEventArgs e){
        try{Process.Start(new ProcessStartInfo("ms-settings:sound"){UseShellExecute=true});}
        catch{ShowError("Откройте параметры звука Windows.");}
    }
    async void TestVoice(object o,RoutedEventArgs e){
        if(busy)return;
        var active=Begin();
        try{await speaker.Say("Привет, я Саймон. Раз, два, три.",(string)Voices.SelectedItem,active.Token);}
        catch(OperationCanceledException){}
        catch{ShowError("Голос недоступен. Проверьте речевой пакет Windows.");}
        finally{End(active);}
    }
    CancellationTokenSource Begin(){
        busy=true;
        return turn=new CancellationTokenSource();
    }
    void End(CancellationTokenSource active){
        if(turn==active){
            busy=false;turn=null;guard=Now+0.35;Interlocked.Increment(ref version);
        }
        active.Dispose();
    }
    void Stop(){
        turn?.Cancel();turn=null;busy=false;guard=Now+0.22;Interlocked.Increment(ref version);
        speaker.Cancel();history.Clear();dialogue.Reset();
        Status.Text=mic==null?"Остановлено. Микрофон выключен.":"Остановлено. Жду новое «Саймон».";
    }
    void StopClick(object o,RoutedEventArgs e)=>Stop();
    void OnKey(object o,KeyEventArgs e){if(e.Key==Key.Escape){Stop();e.Handled=true;}}
    void ClearChat(object o,RoutedEventArgs e){Stop();Messages.Children.Clear();}
    void Bubble(string who,string text){
        if(Messages.Children.Count>80)Messages.Children.RemoveAt(0);
        var stack=new StackPanel();
        stack.Children.Add(new TextBlock{Text=who,FontWeight=FontWeights.SemiBold,Foreground=(Brush)FindResource("Mint")});
        stack.Children.Add(new TextBlock{Text=text,TextWrapping=TextWrapping.Wrap,FontSize=16,Margin=new Thickness(0,5,0,4)});
        Messages.Children.Add(new Border{Child=stack,Padding=new Thickness(15),Margin=new Thickness(0,2,8,9),CornerRadius=new CornerRadius(12),
            Background=new SolidColorBrush(who=="Саймон"?Color.FromRgb(34,51,54):Color.FromRgb(40,45,60))});
        ChatScroll.ScrollToEnd();
    }
    async void Microphone(object o,RoutedEventArgs e){
        if(mic!=null){mic.Cancel();Stop();MicButton.IsEnabled=false;return;}
        if(MessageBox.Show("Включить микрофон этого ПК до отключения или закрытия Studio? Речь обрабатывается на ПК. Любой рядом сможет вызвать сохранённые команды. Предупредите присутствующих.",
            "Микрофон Simon Studio",MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return;
        var current=mic=new CancellationTokenSource();
        MicButton.Content="Выключить микрофон";MicState.Text="Загружаю Vosk…";
        try{
            await Task.Run(()=>Sound.Listen(
                ()=>Dispatcher.BeginInvoke(()=>{if(mic==current&&!current.IsCancellationRequested){MicState.Text="●  Микрофон включён";Status.Text="Скажите «Саймон, который час?»";}}),
                text=>{
                    int sent=Volatile.Read(ref version);
                    Dispatcher.BeginInvoke(()=>{if(!closing&&mic==current&&!current.IsCancellationRequested&&sent==version)Input(text,true);});
                },()=>Volatile.Read(ref version),current.Token));
        }catch(OperationCanceledException){}
        catch{Stop();ShowError("Нет звука. Проверьте микрофон, разрешение Windows и установку Vosk.");}
        finally{
            mic=null;current.Dispose();MicButton.IsEnabled=true;MicButton.Content="Включить микрофон";MicState.Text="Микрофон выключен";
            if(Status.Text.StartsWith("Остановлено."))Status.Text="Микрофон выключен.";
        }
    }
    void Send(object o,RoutedEventArgs e){var text=Message.Text.Trim();if(text.Length==0)return;Message.Clear();Input(text,false);}
    void ChatKey(object o,KeyEventArgs e){if(e.Key==Key.Enter){e.Handled=true;Send(o,e);}}
    void Input(string text,bool voice){
        if(voice&&Now<guard&&!Rules.Stop(Rules.Clean(text)))return;
        if(busy){
            var s=Rules.Clean(text);
            if(Rules.Stop(s)||s.StartsWith("саймон ")&&Rules.Stop(s[7..]))Stop();
            else if(!voice)Status.Text="Сначала нажмите «Стоп» или дождитесь ответа.";
            return;
        }
        var intent=dialogue.Route(text,voice,profile,Now);
        if(intent.Kind=="ignore"){if(!voice)Status.Text="Команда отключена.";return;}
        if(intent.Kind=="stop"){Stop();return;}
        if(intent.Kind=="wake"){Status.Text="Слушаю вопрос…";SystemSounds.Asterisk.Play();return;}
        Bubble("Вы",text);
        Respond(intent,false);
    }
    void TestRule(object o,RoutedEventArgs e){
        if(busy||StepEditor.IsVisible){ShowError("Завершите редактирование или остановите ответ.");return;}
        var rule=Current();
        try{Rules.Validate(profile with {Rules=[rule]});}
        catch(ArgumentException ex){ShowError(ex.Message);return;}
        if(MessageBox.Show("Выполнить сейчас?\n\n"+string.Join("\n",rule.Steps.Select(x=>x.Kind=="app"?x.Target:x.ToString())),
              "Проверка действий",MessageBoxButton.YesNo)==MessageBoxResult.Yes)Respond(new("run","",rule),true);
    }
    async void Respond(Intent intent,bool test){
        var active=Begin();var token=active.Token;bool speaking=false;
        try{
            string answer;
            if(intent.Rule is Rule rule){
                Status.Text="Выполняю действия…";
                foreach(var step in rule.Steps){
                    token.ThrowIfCancellationRequested();
                    Platform.Run(step);
                    await Task.Delay(180,token);
                }
                answer=Replies.Pick(rule);
            }else if(intent.Kind=="clock")answer="Сейчас "+DateTime.Now.ToString("HH:mm")+".";
            else{
                Status.Text="Думаю на этом компьютере… При первом вопросе загружаю модель.";
                answer=await brain.Ask(intent.Text,profile,history.ToArray(),token);
                token.ThrowIfCancellationRequested();
                history.Add((intent.Text,answer));if(history.Count>2)history.RemoveAt(0);
            }
            token.ThrowIfCancellationRequested();
            Bubble("Саймон",answer);
            Status.Text=answer.Length<=115?answer:"Ответ в разделе «Диалог».";
            speaking=true;
            await speaker.Say(answer,profile.Voice,token);
            token.ThrowIfCancellationRequested();
            if(!test&&mic!=null)dialogue.Follow(Now);
        }catch(OperationCanceledException){}
        catch{
            if(!token.IsCancellationRequested)ShowError(speaking?"Текст в диалоге. Проверьте голос Windows.":intent.Kind=="run"?
                "Не удалось выполнить действие. Проверьте путь к программе или установку игры.":"Модель не ответила. Проверьте свободную память и компоненты Visual C++.");
        }finally{End(active);}
    }
}
