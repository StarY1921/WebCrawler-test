using System;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using Windows.Data.Pdf;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Storage.Streams;
using Microsoft.Web.WebView2.Core;
using System.Windows.Forms;
using System.Collections.Generic;

partial class Station {
    static async Task<T> Finish<T>(Windows.Foundation.IAsyncOperation<T> op){
        while(op.Status==Windows.Foundation.AsyncStatus.Started)await Task.Delay(15);
        return op.GetResults();
    }
    static async Task Finish(Windows.Foundation.IAsyncAction op){
        while(op.Status==Windows.Foundation.AsyncStatus.Started)await Task.Delay(15);
        op.GetResults();
    }
    static async Task<InMemoryRandomAccessStream> StreamOf(byte[] bytes) {
        var stream=new InMemoryRandomAccessStream();
        using(var writer=new DataWriter(stream)){
            writer.WriteBytes(bytes);await Finish(writer.StoreAsync());writer.DetachStream();
        }
        stream.Seek(0);return stream;
    }

    static async Task<string> Scan(InMemoryRandomAccessStream stream){
        var engine=OcrEngine.TryCreateFromUserProfileLanguages();
        if(engine==null)throw new Exception();
        stream.Seek(0);
        var decoder=await Finish(BitmapDecoder.CreateAsync(stream));
        if(decoder.PixelWidth>4096 || decoder.PixelHeight>4096)throw new Exception();
        using(var bitmap=await Finish(decoder.GetSoftwareBitmapAsync(BitmapPixelFormat.Bgra8,BitmapAlphaMode.Premultiplied))){
            var result=await Finish(engine.RecognizeAsync(bitmap));
            return result.Text;
        }
    }

    async void MediaCommand(string message){
        var fields=message.Split(new[]{':'},5);
        if(fields.Length!=5)return;
        var id=fields[1];var op=fields[2];
        string result="";
        try{
            if(fields[4].Length>32000000)throw new Exception();
            var bytes=Convert.FromBase64String(fields[4]);
            using(var input=await StreamOf(bytes)){
                if(op=="ocr")result=await Scan(input);
                if(op=="pdf"){
                    var pdf=await Finish(PdfDocument.LoadFromStreamAsync(input));
                    using(var page=pdf.GetPage(UInt32.Parse(fields[3])))
                    using(var output=new InMemoryRandomAccessStream()){
                        var options=new PdfPageRenderOptions();
                        double factor=1800.0/Math.Max(page.Size.Height,page.Size.Width);
                        options.DestinationWidth=(uint)Math.Max(1,page.Size.Width*factor);
                        options.DestinationHeight=(uint)Math.Max(1,page.Size.Height*factor);
                        await Finish(page.RenderToStreamAsync(output,options));
                        string text="";
                        try{text=await Scan(output);}catch(Exception){}
                        output.Seek(0);
                        var png=new byte[(int)output.Size];
                        using(var reader=new DataReader(output)){
                            await Finish(reader.LoadAsync((uint)png.Length));reader.ReadBytes(png);
                        }
                        result=pdf.PageCount+"|"+Convert.ToBase64String(png)+"|"+text;
                    }
                }
            }
            Report(0,"media"+id,result);
        }catch(Exception ex){if(proof)Console.Error.WriteLine(ex);Report(0,"media"+id,"!error");}
    }

    int nextDownload;
    readonly Dictionary<int,CoreWebView2DownloadOperation> downloads=new Dictionary<int,CoreWebView2DownloadOperation>();
    async void Download(object sender, CoreWebView2DownloadStartingEventArgs e){
        var deferral=e.GetDeferral();
        try{
            await Task.Yield();
            ChooseDownload(e);
        }catch(Exception){e.Cancel=true;}
        finally{deferral.Complete();}
    }

    void ChooseDownload(CoreWebView2DownloadStartingEventArgs e){
        e.Cancel=true;
        var download=e.DownloadOperation;
        using(var picker=new SaveFileDialog()){
            picker.FileName=Path.GetFileName(e.ResultFilePath);
            picker.Title="保存下载文件";
            if(picker.ShowDialog(this)!=DialogResult.OK)return;
            e.ResultFilePath=picker.FileName;
        }
        e.Cancel=false;e.Handled=true;
        int id=++nextDownload;
        downloads[id]=download;
        string name=Path.GetFileName(e.ResultFilePath);
        Action update=()=>{
            Report(id,"download",download.State+"|"+download.BytesReceived+"|"+download.TotalBytesToReceive+"|"+name);
            if(download.State!=CoreWebView2DownloadState.InProgress)downloads.Remove(id);
        };
        download.BytesReceivedChanged+=(s,a)=>update();
        download.StateChanged+=(s,a)=>update();
        update();
    }
}
