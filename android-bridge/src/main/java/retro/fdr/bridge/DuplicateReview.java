package retro.fdr.bridge;

import android.content.Context;
import android.graphics.*;
import android.os.Build;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.regex.*;
import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.json.*;

final class DuplicateReview {
    static final String REPO="feverdreamsretro/feverdreamsretro.github.io";
    static final String REPORT="https://raw.githubusercontent.com/"+REPO+"/main/duplicate_review.json";
    static final String FIELDS="id,name,size,sha256Checksum,md5Checksum,mimeType,parents,trashed,properties";
    static final Pattern HASH=Pattern.compile("[a-f0-9]{64}"), ID=Pattern.compile("[0-9]{5,30}");
    static final Pattern PAIR=Pattern.compile("\\| FDR ([0-9]+) \\| FDR ([0-9]+) \\|");
    static final class Ref {
        String id; int code; Bitmap image;
    }
    static final class Item {
        String id, name, hash, md5, parent, issueUrl, reviewKey, fullId;
        long size; Bitmap image; List<Ref> refs=new ArrayList<>();
        boolean published(){return issueUrl!=null;}
    }
    static final class Result {
        List<Item> items=new ArrayList<>(); String message="";
    }
    static byte[] sha(byte[] data)throws Exception{return MessageDigest.getInstance("SHA-256").digest(data);}
    static byte[] utf(String s){return s.getBytes(StandardCharsets.UTF_8);}
    static byte[] unhex(String s)throws IOException{
        if(!HASH.matcher(s).matches())throw new IOException("Checksum inválido.");
        byte[] out=new byte[32];for(int i=0;i<32;i++)out[i]=(byte)Integer.parseInt(s.substring(2*i,2*i+2),16);
        return out;
    }
    static byte[] key(String hash)throws Exception{
        MessageDigest d=MessageDigest.getInstance("SHA-256");d.update(utf("FDR-review-key-v1"));return d.digest(unhex(hash));
    }
    static String lookup(byte[] key)throws Exception{
        Mac mac=Mac.getInstance("HmacSHA256");mac.init(new SecretKeySpec(key,"HmacSHA256"));return Store.hex(mac.doFinal(utf("lookup")));
    }
    static List<String> refs(JSONObject report,String hash)throws Exception{
        byte[] key=key(hash);String lookup=lookup(key);
        JSONArray entries=report.getJSONArray("reviews");
        for(int i=0;i<entries.length();i++){
            JSONObject e=entries.getJSONObject(i);if(!lookup.equals(e.getString("lookup")))continue;
            byte[] raw=Base64.decode(e.getString("sealed"),Base64.DEFAULT);
            if(raw.length<28||raw.length>100_000)throw new IOException("Relatório inválido.");
            Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE,new SecretKeySpec(key,"AES"),new GCMParameterSpec(128,Arrays.copyOf(raw,12)));
            cipher.updateAAD(utf("FDR-review-v1"));
            JSONArray a=new JSONArray(new String(cipher.doFinal(Arrays.copyOfRange(raw,12,raw.length)),StandardCharsets.UTF_8));
            ArrayList<String> ids=new ArrayList<>();for(int j=0;j<a.length();j++){
                String id=a.getString(j);if(!ID.matcher(id).matches())throw new IOException("Referência inválida.");
                ids.add(id);
            }
            Collections.sort(ids);return ids;
        }
        return Collections.emptyList();
    }
    static byte[] get(String url,int limit)throws Exception{
        HttpURLConnection c=(HttpURLConnection)new URL(url).openConnection();
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(15000);c.setReadTimeout(40000);
        c.setRequestProperty("User-Agent","FDR-Bridge");c.setRequestProperty("Cache-Control","no-cache");
        try{if(c.getResponseCode()!=200)throw new IOException("Relatório ou imagem indisponível (HTTP "+c.getResponseCode()+").");return Cloud.read(c.getInputStream(),limit);}
        finally{c.disconnect();}
    }
    static JSONObject report()throws Exception{
        JSONObject r=new JSONObject(new String(get(REPORT+"?v="+System.currentTimeMillis(),2_000_000),StandardCharsets.UTF_8));
        if(r.getInt("version")!=1)throw new IOException("Versão de relatório incompatível.");
        return r;
    }
    static Bitmap bitmap(byte[] bytes)throws Exception{
        if(Build.VERSION.SDK_INT>=28){
            return ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(bytes)),(decoder,info,source)->{
                int width=info.getSize().getWidth(),height=info.getSize().getHeight();
                if((long)width*height>60_000_000L)throw new IllegalArgumentException("Imagem muito grande.");
                float scale=Math.min(1,600f/Math.max(width,height));decoder.setTargetSize(Math.max(1,Math.round(width*scale)),Math.max(1,Math.round(height*scale)));
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
            });
        }
        BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(bytes,0,bytes.length,o);
        if(o.outWidth<=0||o.outHeight<=0||(long)o.outWidth*o.outHeight>60_000_000L)throw new IOException("Imagem inválida.");
        o.inSampleSize=1;while(Math.max(o.outWidth,o.outHeight)/o.inSampleSize>1200)o.inSampleSize*=2;
        o.inJustDecodeBounds=false;Bitmap b=BitmapFactory.decodeByteArray(bytes,0,bytes.length,o);if(b==null)throw new IOException("Imagem inválida.");return b;
    }
    static Cloud drive(Context c)throws Exception{
        String email=Store.prefs(c).getString("email","");
        if(email.isEmpty()||!Store.prefs(c).getBoolean("authorized",false))throw new IOException("Conecte o Google Drive para revisar a fila.");
        Cloud d=new Cloud(Cloud.silent(c,email));d.verifyAccount(email);return d;
    }
    static String hash(JSONObject f,Cloud d)throws Exception{
        String hash=f.optString("sha256Checksum","").toLowerCase(Locale.ROOT);
        if(HASH.matcher(hash).matches())return hash;
        // Drive can omit SHA-256 for some files. Fall back to the exact bytes.
        return Store.hex(sha(download(d,f)));
    }
    static byte[] download(Cloud d,JSONObject f)throws Exception{
        long size=f.optLong("size",0);if(size<=0||size>Store.MAX_BYTES)throw new IOException("Arquivo grande demais ou indisponível.");
        HttpURLConnection c=d.open(Cloud.API+"/files/"+Cloud.enc(f.getString("id"))+"?alt=media&supportsAllDrives=true","GET",true);
        try{if(c.getResponseCode()!=200)throw new IOException("Não foi possível abrir a foto do Drive.");
            byte[] raw=Cloud.read(c.getInputStream(),(int)Store.MAX_BYTES);if(raw.length!=size)throw new IOException("Arquivo mudou; atualize a revisão.");return raw;}
        finally{c.disconnect();}
    }
    static Ref ref(JSONObject r,Map<String,Ref> cache)throws Exception{
        String id=r.getString("id");if(!ID.matcher(id).matches())throw new IOException("Referência inválida.");
        if(cache.containsKey(id))return cache.get(id);
        Ref x=new Ref();x.id=id;x.code=r.getInt("code");x.image=bitmap(get(Cloud.WEB+"photographs/thumbnails/"+id+".jpg",1_000_000));cache.put(id,x);return x;
    }
    static Result scan(Context context)throws Exception{
        Result result=new Result();
        JSONArray archive=Cloud.deployedArchive();Map<String,JSONObject> byId=new HashMap<>();Map<Integer,JSONObject> byCode=new HashMap<>();
        for(int i=0;i<archive.length();i++){JSONObject r=archive.getJSONObject(i);byId.put(r.getString("id"),r);byCode.put(r.getInt("code"),r);}
        Map<String,Ref> cache=new HashMap<>();
        try{
            JSONObject report=report();Cloud d=drive(context);String queue=d.folder("FDR_To_Publish");
            List<JSONObject> files=d.list("'"+Cloud.esc(queue)+"' in parents and trashed = false",FIELDS);
            int unresolved=0;
            for(JSONObject f:files){
                if(!Arrays.asList("image/jpeg","image/png","image/webp").contains(f.optString("mimeType")))continue;
                try{
                    String hash=hash(f,d);List<String> ids=refs(report,hash);if(ids.isEmpty())continue;
                    JSONObject props=f.optJSONObject("properties");
                    if(props!=null&&approval(hash,ids).equals(props.optString("fdrDuplicateApproval")))continue;
                    Store.Photo p=new Store.Photo();p.hash=hash;
                    if(byId.containsKey(p.id()))continue;
                    Item x=new Item();x.hash=hash;x.id=f.getString("id");x.name=f.getString("name");x.parent=queue;x.size=f.getLong("size");
                    x.md5=f.optString("md5Checksum","");
                    byte[] raw=download(d,f);if(!hash.equals(Store.hex(sha(raw))))throw new IOException("Arquivo mudou.");
                    x.image=bitmap(raw);
                    for(String id:ids){JSONObject r=byId.get(id);if(r==null)throw new IOException("Referência aguardando publicação.");x.refs.add(ref(r,cache));}
                    result.items.add(x);
                }catch(Exception e){unresolved++;}
            }
            result.message=unresolved==0?"Fila conferida com o último relatório do GitHub.":unresolved+" item(ns) ainda não puderam ser conferidos. Atualize mais tarde.";
        }catch(Exception e){result.message="Fila: "+e.getMessage();}
        try{
            for(int page=1;page<=10;page++){
                JSONArray issues=new JSONArray(new String(get("https://api.github.com/repos/"+REPO+"/issues?state=open&per_page=100&page="+page,10_000_000),StandardCharsets.UTF_8));
                for(int i=0;i<issues.length();i++){
                    JSONObject issue=issues.getJSONObject(i);
                    if(issue.has("pull_request")||!"github-actions[bot]".equals(issue.getJSONObject("user").optString("login"))||
                            !issue.optString("title").startsWith("FDR | Conferir possíveis repetições"))continue;
                    int number=issue.getInt("number");Matcher m=PAIR.matcher(issue.optString("body"));
                    while(m.find()){
                        int a=Integer.parseInt(m.group(1)),b=Integer.parseInt(m.group(2));
                        String reviewKey="audit_review_"+number+"_"+a+"_"+b;
                        if(Store.prefs(context).getBoolean(reviewKey,false)||!byCode.containsKey(a)||!byCode.containsKey(b))continue;
                        Ref first=ref(byCode.get(a),cache);Item x=new Item();x.name=String.format(Locale.ROOT,"FDR %04d",a);x.fullId=first.id;x.image=first.image;x.refs.add(ref(byCode.get(b),cache));
                        x.issueUrl="https://github.com/"+REPO+"/issues/"+number;x.reviewKey=reviewKey;result.items.add(x);
                    }
                }
                if(issues.length()<100)break;
            }
        }catch(Exception e){result.message+="\nAuditoria diária indisponível; tente novamente.";}
        return result;
    }
    static String approval(String hash,List<String> refs)throws Exception{
        ArrayList<String> ids=new ArrayList<>(refs);Collections.sort(ids);
        return Store.hex(sha(utf(hash+":"+String.join(",",ids))));
    }
    static void decide(Context c,Item item,boolean keep)throws Exception{
        synchronized(Store.SCAN_LOCK){
            Cloud d=drive(c);String queue=d.folder("FDR_To_Publish");
            if(!queue.equals(item.parent))throw new IOException("A pasta de publicação mudou.");
            JSONObject f=d.json("GET","/files/"+Cloud.enc(item.id)+"?supportsAllDrives=true&fields="+Cloud.enc(FIELDS),null);
            JSONArray parents=f.optJSONArray("parents");
            if(f.optBoolean("trashed")||parents==null||parents.length()!=1||!queue.equals(parents.getString(0))||!item.hash.equals(hash(f,d)))throw new IOException("Arquivo mudou ou saiu da fila; atualize.");
            Store.Photo p=new Store.Photo();p.hash=item.hash;p.md5=item.md5;p.size=item.size;
            if(Cloud.deployed().contains(p.id()))throw new IOException("A foto já foi publicada; atualize.");
            List<String> expected=new ArrayList<>();for(Ref r:item.refs)expected.add(r.id);Collections.sort(expected);
            if(!expected.equals(refs(report(),item.hash)))throw new IOException("O relatório mudou; revise novamente.");
            if(keep){
                JSONObject changed=d.json("PATCH","/files/"+Cloud.enc(item.id)+"?supportsAllDrives=true&fields="+Cloud.enc("id,properties"),
                        new JSONObject().put("properties",new JSONObject().put("fdrDuplicateApproval",approval(item.hash,expected))));
                if(!item.id.equals(changed.optString("id"))||!approval(item.hash,expected).equals(changed.getJSONObject("properties").optString("fdrDuplicateApproval")))throw new IOException("A autorização não foi confirmada.");
            }else{
                String master=d.folder("FDR_Master Archive");
                try(Store s=new Store(c)){s.archiveDuplicate(item.hash);}
                // Move the actual queue file into Master Archive. Do not delete
                // even when another exact copy already exists in that archive.
                JSONObject moved=d.move(item.id,queue,master,p);
                if(!item.id.equals(moved.optString("id")))throw new IOException("O Drive não confirmou a movimentação.");
            }
        }
    }
}
