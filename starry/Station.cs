using System;
using System.IO;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class Station : Form {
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
                    foreach(string theme in new[]{"day","dusk","night"})
                        if(json=="\"theme:"+theme+"\""){Theme(theme);return;}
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
        foreach(string name in new[]{"home","options","dusk","night","line","cut","dial","factory","sample","archive","import","saved","review"}) {
            await view.ExecuteScriptAsync("window.verify('"+name+"')");
            await Task.Delay(1350);
            string state = await view.ExecuteScriptAsync("document.body.dataset.proof");
            Console.Error.WriteLine(name+" "+state);
            if(state=="null" || state.IndexOf(name)<0) {Fail();return;}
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
