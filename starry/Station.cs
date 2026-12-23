using System;
using System.IO;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

partial class Station : Form {
    const string Root = "https://starry.invalid/";
    readonly WebView2 view = new WebView2();
    readonly bool proof;
    bool ready;
    readonly bool smoke;
    readonly Panel bar = new Panel {Dock=DockStyle.Top, Height=32};
    readonly Button minimize = new Button(), maximize = new Button(), exit = new Button();

    // Keep the system resizing frame and the taskbar's standard window commands.
    protected override CreateParams CreateParams {
        get {
            var cp = base.CreateParams;
            cp.Style &= ~0x00C00000; // WS_CAPTION
            return cp;
        }
    }
    [DllImport("user32.dll")] static extern bool ReleaseCapture();
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);

    void Theme(string name) {
        bool night = name == "night";
        bar.BackColor = night ? Color.FromArgb(16,20,24) : name=="dusk" ?
            Color.FromArgb(245,230,211) : Color.FromArgb(244,244,240);
        bar.ForeColor = night ? Color.WhiteSmoke : Color.FromArgb(25,28,31);
        foreach(Button b in new[]{minimize,maximize,exit}) {
            b.BackColor = bar.BackColor;
            b.FlatAppearance.MouseOverBackColor = b==exit ? Color.FromArgb(255,222,0) :
                night ? Color.FromArgb(50,60,66) : Color.FromArgb(225,224,216);
        }
        bar.Invalidate(true);
    }

    void AddControl(Button b, string name) {
        b.Dock=DockStyle.Right;
        b.Width=46;
        b.AccessibleName=name;
        b.FlatStyle=FlatStyle.Flat;
        b.FlatAppearance.BorderSize=0;
        b.FlatAppearance.MouseDownBackColor=Color.FromArgb(230,198,0);
        b.Paint+=(s,e)=>{
            var g=e.Graphics;
            int x=b.Width/2, y=b.Height/2;
            int r=Math.Max(5,b.Height/7);
            using(var p=new Pen(b==exit && b.ClientRectangle.Contains(b.PointToClient(Cursor.Position)) ?
                    Color.Black : bar.ForeColor, Math.Max(1,b.Height/26f))) {
                if(b==exit) {
                    g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                    g.DrawLine(p,x-r,y-r,x+r,y+r);
                    g.DrawLine(p,x-r,y+r,x+r,y-r);
                } else if(b==minimize) g.DrawLine(p,x-r,y,x+r,y);
                else if(WindowState==FormWindowState.Maximized) {
                    g.DrawLines(p,new[]{new Point(x-r+2,y-r+2),new Point(x-r+2,y-r),
                        new Point(x+r,y-r),new Point(x+r,y+r-2),new Point(x+r-2,y+r-2)});
                    g.DrawRectangle(p,x-r,y-r+2,r*2-2,r*2-2);
                } else g.DrawRectangle(p,x-r,y-r,r*2,r*2);
            }
        };
        bar.Controls.Add(b);
    }

    Rectangle videoRestore;
    FormWindowState videoState;
    FormBorderStyle videoBorder;
    bool videoFull;

    void VideoBounds(bool enter) {
        if(enter==videoFull)return;
        videoFull=enter;
        SuspendLayout();
        try {
            if(enter){
                var target=Screen.FromControl(this).Bounds;
                videoState=WindowState;
                videoBorder=FormBorderStyle;
                videoRestore=WindowState==FormWindowState.Normal?Bounds:RestoreBounds;
                WindowState=FormWindowState.Normal;
                bar.Hide();
                FormBorderStyle=FormBorderStyle.None;
                Bounds=target;
            }else{
                FormBorderStyle=videoBorder;
                Bounds=videoRestore;
                bar.Show();
                WindowState=videoState;
            }
        } finally { ResumeLayout(true); }
    }

    void Caption() {
        AddControl(minimize,"最小化");
        AddControl(maximize,"最大化");
        AddControl(exit,"关闭窗口");
        exit.Click+=(s,e)=>Close();
        minimize.Click+=(s,e)=>WindowState=FormWindowState.Minimized;
        maximize.Click+=(s,e)=>WindowState=WindowState==FormWindowState.Maximized ?
            FormWindowState.Normal : FormWindowState.Maximized;
        Resize+=(s,e)=>{
            maximize.AccessibleName=WindowState==FormWindowState.Maximized?"还原":"最大化";
            maximize.Invalidate();
        };
        bar.MouseDown+=(s,e)=>{
            if(e.Button!=MouseButtons.Left)return;
            if(e.Clicks==2){maximize.PerformClick();return;}
            ReleaseCapture();
            SendMessage(Handle,0xA1,(IntPtr)2,(IntPtr)CursorPosition());
        };
        bar.Paint+=(s,e)=>{
            int y=bar.Height/2;
            using(var pen=new Pen(Color.FromArgb(255,222,0),4))
                for(int i=0;i<3;i++)e.Graphics.DrawLine(pen,16+6*i,y+5,20+6*i,y-5);
            using(var font=new Font("Consolas",9,FontStyle.Bold))
                TextRenderer.DrawText(e.Graphics,"STARRY   /   OR–21",font,
                    new Rectangle(45,0,240,bar.Height),bar.ForeColor,TextFormatFlags.VerticalCenter);
            using(var pen=new Pen(Color.FromArgb(45,bar.ForeColor)))
                e.Graphics.DrawLine(pen,0,bar.Height-1,bar.Width,bar.Height-1);
        };
        Theme("day");
        Controls.Add(bar);
    }

    static int CursorPosition() {
        Point p=Cursor.Position;
        return (p.X & 65535) | (p.Y << 16);
    }
    static readonly string Folder = AppDomain.CurrentDomain.BaseDirectory;

    [STAThread]
    static int Main(string[] args) {
        Console.SetIn(new StreamReader(Console.OpenStandardInput(),new UTF8Encoding(false)));
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)){AutoFlush=true});
        Application.EnableVisualStyles();
        Application.Run(new Station(Array.IndexOf(args,"--proof") >= 0, Array.IndexOf(args,"--smoke") >= 0));
        return Environment.ExitCode;
    }

    Station(bool check, bool test) {
        smoke = test;
        proof = check;
        Text = "星  STARRY    /    信息观测站";
        Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.Dpi;
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new System.Drawing.Size(900,615);
        var screen = Screen.PrimaryScreen.WorkingArea;
        Size = new System.Drawing.Size(Math.Min(1450,screen.Width),Math.Min(900,screen.Height));
        BackColor = System.Drawing.Color.FromArgb(242,243,238);
        var splash = new Label {Text="✦    S T A R R Y     /     星", Dock=DockStyle.Fill,
            Font=new System.Drawing.Font("Segoe UI",24,System.Drawing.FontStyle.Bold),
            TextAlign=System.Drawing.ContentAlignment.MiddleCenter};
        Controls.Add(splash);
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = BackColor;
        Controls.Add(view);
        Caption();
        Shown += async (s,e) => {
            try {
                var profile = proof || smoke ? Path.Combine(Folder,"..","data","Verify") :
                    Path.Combine(Folder,"..","data","StarryWebView");
                profile=Path.GetFullPath(profile);
                Directory.CreateDirectory(profile);
                var env = await CoreWebView2Environment.CreateAsync(null,profile);
                await view.EnsureCoreWebView2Async(env);
                var core = view.CoreWebView2;
                core.ContainsFullScreenElementChanged+=(sender,args)=>VideoBounds(core.ContainsFullScreenElement);
                core.Settings.AreDefaultContextMenusEnabled = false;
                core.Settings.AreDevToolsEnabled = false;
                core.Settings.IsStatusBarEnabled = false;
                core.SetVirtualHostNameToFolderMapping("starry.invalid",Path.Combine(Folder,"web"),
                    CoreWebView2HostResourceAccessKind.Deny);
                core.NavigationStarting += (a,b) => { b.Cancel = b.Uri != Root+"index.html"; };
                core.NewWindowRequested += (a,b) => { b.Handled=true; };
                core.PermissionRequested += (a,b) => { b.State=CoreWebView2PermissionState.Deny; };
                core.WebMessageReceived += (a,b) => {
                    if(b.Source != Root+"index.html") return;
                    if(b.WebMessageAsJson == "\"ready\"") {ready=true; splash.Hide(); return;}
                    var json=b.WebMessageAsJson;
                    if(json=="\"video:on\""||json=="\"video:off\""){
                        VideoBounds(json=="\"video:on\""||core.ContainsFullScreenElement);return;
                    }
                    if(json.StartsWith("\"media:")){MediaCommand(json.Trim('"'));return;}
                    foreach(string theme in new[]{"day","dusk","night"})
                        if(json=="\"theme:"+theme+"\""){Theme(theme);return;}
                    if(json.StartsWith("\"tab:")){Browser(json.Trim('"'));return;}
                    if(json.StartsWith("\"choose:") && json.EndsWith("\"")){
                        var parts=json.Trim('"').Split(':');
                        int seq;
                        if(parts.Length!=3 || !int.TryParse(parts[2],out seq))return;
                        string path="";
                        if(parts[1]=="folder"){
                            using(var picker=new FolderBrowserDialog()){
                                picker.Description="选择离线样本目录";
                                if(picker.ShowDialog(this)==DialogResult.OK)path=picker.SelectedPath;
                            }
                        }else{
                            using(var picker=new OpenFileDialog()){
                                picker.Title="星 STARRY · 选择本机文件";
                                picker.RestoreDirectory=true;
                                picker.Filter="数据、配置与站点包|*.csv;*.json;*.jsonl;*.txt;*.har;*.yaml;*.yml;*.zip|所有文件|*.*";
                                if(picker.ShowDialog(this)==DialogResult.OK)path=picker.FileName;
                            }
                        }
                        Console.WriteLine("@file "+seq+" "+Convert.ToBase64String(Encoding.UTF8.GetBytes(path)));
                        return;
                    }
                    if(json.Length < 3000000) Console.WriteLine(json);
                };
                core.ProcessFailed += (a,b) => {if(b.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited) Fail();};
                core.Navigate(Root+"index.html");
                Listen();
                for(int n=0;n<150 && !ready;n++) await Task.Delay(100);
                if(IsDisposed) return;
                if(!ready) {Fail(); return;}
                if(smoke){Close();return;}
                if(proof) await Verify();
            } catch(Exception ex) {Console.Error.WriteLine(ex.ToString()); Fail();}
        };
    }


    readonly System.Collections.Generic.Dictionary<int,WebView2> tabs =
        new System.Collections.Generic.Dictionary<int,WebView2>();
    int activeTab;
    CoreWebView2Environment guest;
    static bool PublicPage(string value) {
        Uri uri;
        return Uri.TryCreate(value,UriKind.Absolute,out uri) && uri.UserInfo=="" &&
            (uri.Scheme=="http"||uri.Scheme=="https") && uri.Host!="starry.invalid";
    }
    void Report(int id,string kind,string value) {
        if(IsDisposed)return;
        var encoded=Convert.ToBase64String(Encoding.UTF8.GetBytes(value??""));
        view.CoreWebView2.PostWebMessageAsString("tab:"+id+":"+kind+":"+encoded);
    }
    async Task OpenTab(int id, WebView2 tab) {
        if(guest==null)guest=await CoreWebView2Environment.CreateAsync(null,
            Path.GetFullPath(Path.Combine(Folder,"..","data",proof?"TestPages":"Pages")));
        if(tab.IsDisposed)return;
        await tab.EnsureCoreWebView2Async(guest);
        if(tab.IsDisposed)return;
        var core=tab.CoreWebView2;
        tab.AllowExternalDrop=false;
        core.Settings.IsWebMessageEnabled=false;
        core.Settings.AreHostObjectsAllowed=false;
        core.Settings.AreDevToolsEnabled=false;
        core.Settings.IsStatusBarEnabled=false;
        core.NavigationStarting+=(s,e)=>{
            if(!PublicPage(e.Uri)&&e.Uri!="about:blank"&&!(proof&&e.Uri.StartsWith("data:text/html")))e.Cancel=true;
        };
        core.PermissionRequested+=(s,e)=>e.State=CoreWebView2PermissionState.Deny;
        core.DownloadStarting+=Download;
        core.NewWindowRequested+=(s,e)=>{e.Handled=true;if(PublicPage(e.Uri))Report(id,"new",e.Uri);};
        core.SourceChanged+=(s,e)=>Report(id,"url",core.Source);
        core.DocumentTitleChanged+=(s,e)=>Report(id,"title",core.DocumentTitle);
        core.NavigationCompleted+=(s,e)=>Report(id,e.IsSuccess?"loaded":"failed",core.Source);
        tab.KeyDown+=(s,e)=>{
            if(e.Control && (e.KeyCode==Keys.O||e.KeyCode==Keys.J||e.KeyCode==Keys.H||e.KeyCode==Keys.K||e.KeyCode==Keys.T||e.KeyCode==Keys.W||e.KeyCode==Keys.L))
            {
                e.Handled=true;
                view.Focus();
                Report(id,"key",e.KeyCode.ToString());
            }
        };
        Report(id,"ready","");
    }
    async void Browser(string value) {
        var p=value.Split(':');
        int id;
        if(p.Length!=4 || !int.TryParse(p[1],out id))return;
        var op=p[2];
        try {
            if(op=="cancel"){
                CoreWebView2DownloadOperation item;
                if(downloads.TryGetValue(id,out item))item.Cancel();
                return;
            }
            WebView2 tab;
            if(op=="hide"){
                activeTab=0;
                foreach(var v in tabs.Values)v.Hide();
                return;
            }
            if(op=="create" && !tabs.ContainsKey(id) && tabs.Count<10){
                tab=new WebView2 { Visible=false };
                tabs.Add(id,tab);
                Controls.Add(tab);
                await OpenTab(id,tab);
                return;
            }
            if(!tabs.TryGetValue(id,out tab))return;
            if(op=="close"){tabs.Remove(id);tab.Dispose();return;}
            if(op=="show"){
                var a=Array.ConvertAll(p[3].Split(','),Int32.Parse);
                if((a.Length!=6&&a.Length!=7)||a[4]<1||a[5]<1)return;
                var x=view.Width/(double)a[4];var y=view.Height/(double)a[5];
                WebView2 other=null;
                if(a.Length==7 && a[6]!=id)tabs.TryGetValue(a[6],out other);
                foreach(var v in tabs.Values)if(v!=tab&&v!=other)v.Hide();
                activeTab=id;
                tab.Bounds=new Rectangle(view.Left+(int)(a[0]*x),view.Top+(int)(a[1]*y),(int)(a[2]*x),(int)(a[3]*y));
                if(other!=null){
                    tab.Width=(tab.Width-6)/2;
                    other.Bounds=new Rectangle(tab.Right+6,tab.Top,tab.Width,tab.Height);
                    other.Show();other.BringToFront();
                }
                tab.Show();tab.BringToFront();return;
            }
            var c=tab.CoreWebView2;
            if(c==null)return;
            if(op=="go"){
                string url=Encoding.UTF8.GetString(Convert.FromBase64String(p[3]));
                if(PublicPage(url))c.Navigate(url);
                else if(proof && url=="proof")c.NavigateToString("<title>STARRY TEST</title><h1>Orbital Station</h1><main><p>Orbital research station visible evidence.</p><textarea>private</textarea><div hidden>private</div></main>");
            }
            if(op=="back"&&c.CanGoBack)c.GoBack();
            if(op=="forward"&&c.CanGoForward)c.GoForward();
            if(op=="reload")c.Reload();
            if(op=="read"){
                var url=c.Source;
                string text=await tab.ExecuteScriptAsync(@"(()=>{
                    const root=document.querySelector('main, [role=main]')||document.body;
                    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
                    let text='',n,count=0;
                    while((n=walker.nextNode()) && text.length<12000 && ++count<15000){
                        const el=n.parentElement;
                        if(!n.data.trim()||el.isContentEditable||el.closest('nav,footer,form,textarea,select,script,style,noscript,[hidden],[aria-hidden=true],[role=textbox]'))continue;
                        if(!el.getClientRects().length||getComputedStyle(el).visibility!=='visible')continue;
                        text+=n.data.trim().slice(0,12000)+'\n';
                    }
                    return Array.from(text).slice(0,12000).join('');
                })()");
                if(tab.IsDisposed)return;
                string source=proof && url=="about:blank"?"https://example.org/station":url;
                Report(id,"read",p[3]+"\n"+(url==c.Source && PublicPage(source)?source:"")+"\n"+text);
                return;
            }
            if(op=="select")Report(id,"selection",await tab.ExecuteScriptAsync("String(window.getSelection()).slice(0,2000)"));
        } catch(Exception){Report(id,"failed","");}
    }

    void Fail(){ Environment.ExitCode=4; if(!IsDisposed) Close(); }

    async void Listen(){
        try {
            while(!IsDisposed) {
                string result=await Task.Run(()=>Console.ReadLine());
                if(result==null) { Close(); return; }
                if(!IsDisposed) view.CoreWebView2.PostWebMessageAsJson(result);
            }
        } catch(Exception) {if(!IsDisposed) Fail();}
    }

    async Task Verify() {
        foreach(string name in new[]{"home","studio","tools","options","dusk","night","line","cut","commands","browser","digest","media","factory","sample","archive","import","saved","review"}) {
            await view.ExecuteScriptAsync("window.verify('"+name+"')");
            for(int i=0;i<80;i++){
                var mark=await view.ExecuteScriptAsync("document.body.dataset.proof");
                if(mark.Contains("\""+name+" /"))break;
                await Task.Delay(150);
            }
            await Task.Delay(1100);
            string state = await view.ExecuteScriptAsync("document.body.dataset.proof");
            Console.Error.WriteLine(name+" "+state);
            if(state=="null" || state.IndexOf(name)<0) {Fail();return;}
            if(name=="media"){
                var previous=Bounds;
                VideoBounds(true);
                await Task.Delay(220);
                if(bar.Visible || view.ClientSize!=Screen.FromControl(this).Bounds.Size){Fail();return;}
                VideoBounds(false);
                await Task.Delay(220);
                if(!bar.Visible || Bounds!=previous){Fail();return;}
            }
            if(name=="browser" && (activeTab==0 || !tabs[activeTab].Visible)){Fail();return;}
            if(name=="browser"){
                var guestTab=tabs[activeTab];
                var heading=await guestTab.ExecuteScriptAsync("document.querySelector('h1').textContent");
                if(heading!="\"Orbital Station\"" || guestTab.CoreWebView2.Settings.IsWebMessageEnabled){Fail();return;}
                using(var guestStream=File.Create(Path.Combine(Folder,"page.png")))
                    await guestTab.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,guestStream);
            }
            using(var stream=File.Create(Path.Combine(Folder,name+".png")))
                await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
        }
        using(var bitmap=new Bitmap(bar.Width,bar.Height)){
            bar.DrawToBitmap(bitmap,bar.ClientRectangle);
            bitmap.Save(Path.Combine(Folder,"caption.png"));
        }
        if(exit.Right!=bar.Width || minimize.Left>=maximize.Left){Fail();return;}
        maximize.PerformClick();
        await Task.Delay(200);
        if(WindowState!=FormWindowState.Maximized){Fail();return;}
        maximize.PerformClick();
        if(WindowState!=FormWindowState.Normal){Fail();return;}
        exit.PerformClick();
    }
}
