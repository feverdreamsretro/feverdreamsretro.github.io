package retro.fdr.bridge;

import android.accounts.Account;
import android.content.Context;
import com.google.android.gms.auth.api.identity.*;
import com.google.android.gms.common.api.Scope;
import com.google.android.gms.tasks.Tasks;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.TimeUnit;
import org.json.*;

final class Cloud {
    static final String API="https://www.googleapis.com/drive/v3";
    static final String WEB="https://feverdreamsretro.github.io/";
    final String token;
    Cloud(String t){token=t;}
    static AuthorizationRequest request(String email){
        return AuthorizationRequest.builder().setAccount(new Account(email,"com.google"))
          .setRequestedScopes(Collections.singletonList(new Scope("https://www.googleapis.com/auth/drive"))).build();
    }
    static String silent(Context c,String email)throws Exception{
        AuthorizationResult r=Tasks.await(Identity.getAuthorizationClient(c).authorize(request(email)),45,TimeUnit.SECONDS);
        if(r.hasResolution()||r.getAccessToken()==null)throw new IOException("Abra o Bridge e autorize o Google Drive.");
        return r.getAccessToken();
    }
    static String enc(String s)throws Exception{return URLEncoder.encode(s,"UTF-8");}
    static String esc(String s){return s.replace("\\","\\\\").replace("'","\\'");}
    static byte[] read(InputStream in,int limit)throws IOException{
        try(InputStream stream=in;ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] buf=new byte[65536];int n;while((n=stream.read(buf))!=-1){if(out.size()+n>limit)throw new IOException("Resposta muito grande.");out.write(buf,0,n);}return out.toByteArray();
        }
    }
    HttpURLConnection open(String url,String method,boolean auth)throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL(url).openConnection();c.setConnectTimeout(20000);c.setReadTimeout(60000);c.setInstanceFollowRedirects(false);c.setRequestMethod(method);c.setRequestProperty("Cache-Control","no-cache");
        if(auth)c.setRequestProperty("Authorization","Bearer "+token);return c;
    }
    JSONObject result(HttpURLConnection c)throws Exception{
        try{int status=c.getResponseCode();if(status<200||status>=300)throw new IOException("Drive HTTP "+status+"; verifique acesso e conexão.");
            return new JSONObject(new String(read(c.getInputStream(),10_000_000),StandardCharsets.UTF_8));}
        finally{c.disconnect();}
    }
    JSONObject json(String method,String path,JSONObject body)throws Exception{
        HttpURLConnection c=open(API+path,method,true);
        try{if(body!=null){c.setDoOutput(true);c.setRequestProperty("Content-Type","application/json; charset=UTF-8");try(OutputStream out=c.getOutputStream()){out.write(body.toString().getBytes(StandardCharsets.UTF_8));}}return result(c);}finally{c.disconnect();}
    }
    List<JSONObject> list(String q,String fields)throws Exception{
        ArrayList<JSONObject> out=new ArrayList<>();String page="";
        for(int i=0;i<100;i++){
            JSONObject r=json("GET","/files?q="+enc(q)+"&pageSize=1000&fields="+enc("nextPageToken,incompleteSearch,files("+fields+")")+(page.isEmpty()?"":"&pageToken="+enc(page)),null);
            if(r.optBoolean("incompleteSearch"))throw new IOException("Listagem incompleta do Drive.");
            JSONArray fs=r.getJSONArray("files");for(int j=0;j<fs.length();j++)out.add(fs.getJSONObject(j));
            page=r.optString("nextPageToken","");if(page.isEmpty())return out;
        }throw new IOException("Limite de páginas do Drive.");
    }
    String folder(String name)throws Exception{
        List<JSONObject> fs=list("'root' in parents and trashed = false and mimeType = 'application/vnd.google-apps.folder' and name = '"+esc(name)+"'","id,name,capabilities(canAddChildren)");
        if(fs.size()!=1||!fs.get(0).optJSONObject("capabilities").optBoolean("canAddChildren"))throw new IOException("Pasta única e gravável necessária: "+name);
        return fs.get(0).getString("id");
    }
    void verifyAccount(String expected)throws Exception{
        String email=json("GET","/about?fields=user(emailAddress)",null).getJSONObject("user").getString("emailAddress");
        if(!email.equalsIgnoreCase(expected))throw new IOException("A conta autorizada não corresponde à configuração.");
    }
    static final String FIELDS="id,name,size,md5Checksum,sha256Checksum,appProperties";
    List<JSONObject> contents(String folder)throws Exception{return list("'"+esc(folder)+"' in parents and trashed = false",FIELDS);}
    static boolean matches(JSONObject f,Store.Photo p){
        if(f.optLong("size",-1)!=p.size)return false;
        String sha=f.optString("sha256Checksum","");
        return !sha.isEmpty()?sha.equalsIgnoreCase(p.hash):f.optString("md5Checksum","").equalsIgnoreCase(p.md5);
    }
    static JSONObject find(List<JSONObject> fs,Store.Photo p){for(JSONObject f:fs)if(matches(f,p))return f;return null;}
    static boolean bridgeOwned(JSONObject f,Store.Photo p){
        JSONObject props=f.optJSONObject("appProperties");
        return props!=null&&p.hash.equals(props.optString("fdrBridgeSha256"))&&matches(f,p);
    }
    void withdrawQueue(String id,String parent,Store.Photo p)throws Exception {
        String fields=FIELDS+",parents,trashed,properties,capabilities(canTrash)";
        JSONObject f=json("GET","/files/"+enc(id)+"?fields="+enc(fields)+"&supportsAllDrives=true",null);
        if(f.optBoolean("trashed"))return;
        JSONArray parents=f.optJSONArray("parents");JSONObject caps=f.optJSONObject("capabilities");
        if(!matches(f,p)||parents==null||parents.length()!=1||!parent.equals(parents.optString(0))||caps==null||!caps.optBoolean("canTrash"))
            throw new IOException("Retirada bloqueada: arquivo ou permissão não confirmados.");
        JSONObject marked=json("PATCH","/files/"+enc(id)+"?fields="+enc("id,properties")+"&supportsAllDrives=true",
            new JSONObject().put("properties",new JSONObject().put("fdrPublicationWithdrawn",p.hash)));
        if(!id.equals(marked.optString("id"))||!p.hash.equals(marked.getJSONObject("properties").optString("fdrPublicationWithdrawn")))
            throw new IOException("O Drive não confirmou o cancelamento.");
        JSONObject changed=json("PATCH","/files/"+enc(id)+"?fields="+enc("id,trashed")+"&supportsAllDrives=true",new JSONObject().put("trashed",true));
        if(!id.equals(changed.optString("id"))||!changed.optBoolean("trashed"))throw new IOException("Drive não confirmou a retirada da fila.");
    }
    static Set<String> committed()throws Exception{
        String url="https://raw.githubusercontent.com/feverdreamsretro/feverdreamsretro.github.io/main/archive.json?v="+System.currentTimeMillis();
        JSONArray a=new JSONArray(new String(DuplicateReview.get(url,12_000_000),StandardCharsets.UTF_8));
        HashSet<String> ids=new HashSet<>();
        for(int i=0;i<a.length();i++)ids.add(a.getJSONObject(i).getString("id"));
        return ids;
    }
    static Set<String> withdrawn()throws Exception{
        String url="https://raw.githubusercontent.com/feverdreamsretro/feverdreamsretro.github.io/main/withdrawn_ids.json?v="+System.currentTimeMillis();
        JSONArray a=new JSONArray(new String(DuplicateReview.get(url,100_000),StandardCharsets.UTF_8));
        HashSet<String> ids=new HashSet<>();
        for(int i=0;i<a.length();i++){String id=a.getString(i);if(!id.matches("[0-9]{5,30}"))throw new IOException("Lista de retiradas inválida.");ids.add(id);}
        return ids;
    }
    void trashMaster(String id,String parent,Store.Photo p)throws Exception {
        String fields=FIELDS+",parents,trashed,capabilities(canTrash)";
        JSONObject f=json("GET","/files/"+enc(id)+"?fields="+enc(fields),null);
        if(f.optBoolean("trashed"))return;
        JSONArray parents=f.optJSONArray("parents");JSONObject caps=f.optJSONObject("capabilities");
        if(!bridgeOwned(f,p)||parents==null||parents.length()!=1||!parent.equals(parents.optString(0))||caps==null||!caps.optBoolean("canTrash"))
            throw new IOException("Exclusão bloqueada: origem ou permissão do arquivo não confirmada.");
        JSONObject changed=json("PATCH","/files/"+enc(id)+"?fields="+enc("id,trashed"),new JSONObject().put("trashed",true));
        if(!id.equals(changed.optString("id"))||!changed.optBoolean("trashed"))throw new IOException("Drive não confirmou o envio à lixeira.");
    }
    JSONObject metadata(String folder,Store.Photo p)throws Exception{
        return new JSONObject().put("name",p.name).put("parents",new JSONArray().put(folder))
            .put("appProperties",new JSONObject().put("fdrBridgeSha256",p.hash));
    }
    JSONObject upload(String folder,Store.Photo p,File file)throws Exception{
        String boundary="fdr-"+UUID.randomUUID();
        byte[] head=("--"+boundary+"\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"+metadata(folder,p)+"\r\n--"+boundary+"\r\nContent-Type: "+p.mime+"\r\n\r\n").getBytes(StandardCharsets.UTF_8);
        byte[] tail=("\r\n--"+boundary+"--\r\n").getBytes(StandardCharsets.UTF_8);
        HttpURLConnection c=open("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields="+enc(FIELDS),"POST",true);
        try{
            c.setDoOutput(true);c.setRequestProperty("Content-Type","multipart/related; boundary="+boundary);c.setFixedLengthStreamingMode(head.length+file.length()+tail.length);
            try(OutputStream out=c.getOutputStream();InputStream in=new FileInputStream(file)){out.write(head);byte[] b=new byte[65536];int n;while((n=in.read(b))!=-1)out.write(b,0,n);out.write(tail);}
            JSONObject f=result(c);if(!matches(f,p))throw new IOException("Checksum do upload não corresponde.");return f;
        }finally{c.disconnect();}
    }
    JSONObject copy(String from,String parent,Store.Photo p)throws Exception{
        JSONObject f=json("POST","/files/"+enc(from)+"/copy?fields="+enc(FIELDS),metadata(parent,p));
        if(!matches(f,p))throw new IOException("Checksum da cópia não corresponde.");return f;
    }
    JSONObject move(String id,String from,String to,Store.Photo p)throws Exception{
        JSONObject f=json("PATCH","/files/"+enc(id)+"?addParents="+enc(to)+"&removeParents="+enc(from)+"&fields="+enc(FIELDS),new JSONObject());
        if(!matches(f,p))throw new IOException("Checksum do arquivo movido não corresponde.");return f;
    }
    static JSONArray deployedArchive()throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL(WEB+"data.js?bridge="+System.currentTimeMillis()).openConnection();
        c.setConnectTimeout(20000);c.setReadTimeout(30000);c.setInstanceFollowRedirects(false);
        try{
            if(c.getResponseCode()!=200)throw new IOException("Site não pôde ser verificado.");
            String body=new String(read(c.getInputStream(),12_000_000),StandardCharsets.UTF_8).trim(),prefix="window.FDR_DATA = ";
            if(!body.startsWith(prefix)||!body.endsWith(";"))throw new IOException("Formato do site mudou.");
            JSONArray a=new JSONObject(body.substring(prefix.length(),body.length()-1)).getJSONArray("archive");
            return a;
        }finally{c.disconnect();}
    }
    static Set<String> deployed()throws Exception{
        JSONArray a=deployedArchive();HashSet<String> ids=new HashSet<>();for(int i=0;i<a.length();i++)ids.add(a.getJSONObject(i).getString("id"));return ids;
    }
}


