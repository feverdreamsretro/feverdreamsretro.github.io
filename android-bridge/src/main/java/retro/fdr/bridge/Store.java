package retro.fdr.bridge;

import android.content.*;
import android.database.Cursor;
import android.database.sqlite.*;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import java.io.*;
import java.security.MessageDigest;
import java.math.BigInteger;
import java.util.*;

final class Store extends SQLiteOpenHelper {
    static final Object SCAN_LOCK = new Object();
    static final long MAX_BYTES = 30_000_000L;
    static final String PREF = "fdr_bridge";
    final Context ctx;
    Store(Context c) { super(c, "bridge.db", null, 1); ctx=c.getApplicationContext(); }
    static SharedPreferences prefs(Context c) { return c.getSharedPreferences(PREF, Context.MODE_PRIVATE); }
    public void onCreate(SQLiteDatabase d) {
        d.execSQL("CREATE TABLE photos(hash TEXT PRIMARY KEY, md5 TEXT NOT NULL, name TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER NOT NULL, added INTEGER NOT NULL, decision INTEGER NOT NULL DEFAULT 0, stage TEXT NOT NULL DEFAULT 'LOCAL', master TEXT, queue TEXT, posted TEXT)");
        d.execSQL("CREATE TABLE seen(k TEXT PRIMARY KEY)");
    }
    public void onUpgrade(SQLiteDatabase d,int a,int b) { throw new IllegalStateException("Migration required"); }
    static final class Photo {
        String hash,md5,name,mime,stage,master,queue,posted; long size,added; int decision;
        String id() { return "9"+String.format(Locale.ROOT,"%028d",new BigInteger(hash.substring(0,32),16).mod(BigInteger.TEN.pow(28))); }
        File file(Context c) { return new File(c.getFilesDir(),"originals/"+hash); }
    }
    List<Photo> all() {
        ArrayList<Photo> out=new ArrayList<>();
        try(Cursor c=getReadableDatabase().rawQuery("SELECT hash,md5,name,mime,size,added,decision,stage,master,queue,posted FROM photos ORDER BY added DESC",null)) {
            while(c.moveToNext()) {
                Photo p=new Photo(); p.hash=c.getString(0);p.md5=c.getString(1);p.name=c.getString(2);p.mime=c.getString(3);p.size=c.getLong(4);p.added=c.getLong(5);p.decision=c.getInt(6);p.stage=c.getString(7);p.master=c.getString(8);p.queue=c.getString(9);p.posted=c.getString(10);out.add(p);
            }
        } return out;
    }
    Photo find(String hash) { for(Photo p:all()) if(p.hash.equals(hash)) return p; return null; }
    boolean decide(String hash,int decision) {
        if(decision!=1&&decision!=2)return false;
        ContentValues v=new ContentValues();v.put("decision",decision);
        return getWritableDatabase().update("photos",v,"hash=? AND decision IN (0,2) AND (queue IS NULL OR queue='') AND (posted IS NULL OR posted='') AND stage NOT IN ('PUBLISHED','QUEUED')",new String[]{hash})==1;
    }
    void archiveDuplicate(String hash) {
        ContentValues v=new ContentValues();v.put("decision",2);v.put("stage","BACKED_UP");v.putNull("queue");
        getWritableDatabase().update("photos",v,"hash=? AND decision=1 AND stage!='PUBLISHED' AND posted IS NULL",new String[]{hash});
    }
    // Local-only dismissal: keep the hash, all file IDs and the original.
    // Decision 5 is terminal for synchronization and needs no schema migration.
    boolean dismissQueueLocal(String hash) {
        ContentValues v=new ContentValues();v.put("decision",5);v.put("stage","LOCAL_DISMISSED");
        return getWritableDatabase().update("photos",v,"hash=? AND (decision=4 OR (decision=1 AND stage!='PUBLISHED'))",new String[]{hash})==1;
    }
    int dismissPublishedQueueLocal(Set<String> published) {
        int count=0;
        for(Photo p:all())if(published.contains(p.id())&&dismissQueueLocal(p.hash))count++;
        return count;
    }
    boolean requestCancel(String hash) {
        ContentValues v=new ContentValues();v.put("decision",4);v.put("stage","CANCEL_PENDING");
        return getWritableDatabase().update("photos",v,"hash=? AND decision=1 AND stage!='PUBLISHED' AND posted IS NULL",new String[]{hash})==1;
    }
    void finishCancel(String hash,String master) {
        ContentValues v=new ContentValues();v.put("decision",2);v.put("stage","BACKED_UP");v.put("master",master);v.putNull("queue");
        getWritableDatabase().update("photos",v,"hash=? AND decision=4",new String[]{hash});
    }
    void cancelAlreadyPublished(String hash) {
        ContentValues v=new ContentValues();v.put("decision",1);v.put("stage","QUEUED");
        getWritableDatabase().update("photos",v,"hash=? AND decision=4",new String[]{hash});
    }
    boolean requestDelete(String hash) {
        ContentValues v=new ContentValues();v.put("decision",3);v.put("stage","DELETE_PENDING");
        return getWritableDatabase().update("photos",v,"hash=? AND decision IN (0,2) AND (queue IS NULL OR queue='') AND (posted IS NULL OR posted='') AND stage NOT IN ('PUBLISHED','QUEUED')",new String[]{hash})==1;
    }
    boolean restoreBlocked(String hash) {
        ContentValues v=new ContentValues();v.put("decision",2);v.put("stage","LOCAL");v.putNull("master");
        return getWritableDatabase().update("photos",v,"hash=? AND decision=3 AND stage='DELETE_BLOCKED'",new String[]{hash})==1;
    }
    void finishDelete(Photo p)throws IOException {
        File f=p.file(ctx);
        if(f.exists()&&!f.delete())throw new IOException("Não foi possível excluir a cópia interna.");
        // Keep the hash as a tombstone; never recreate an identical photo during a scan.
        ContentValues v=new ContentValues();v.put("stage","DELETED");v.putNull("master");v.putNull("queue");v.putNull("posted");
        getWritableDatabase().update("photos",v,"hash=? AND decision=3",new String[]{p.hash});
    }
    void stage(String hash,String stage,String master,String queue,String posted) {
        ContentValues v=new ContentValues();v.put("stage",stage);
        if(master!=null)v.put("master",master);if(queue!=null)v.put("queue",queue);if(posted!=null)v.put("posted",posted);
        getWritableDatabase().update("photos",v,"hash=?",new String[]{hash});
    }
    boolean seen(String k) { try(Cursor c=getReadableDatabase().rawQuery("SELECT 1 FROM seen WHERE k=?",new String[]{k})){return c.moveToFirst();} }
    void mark(String k) {ContentValues v=new ContentValues();v.put("k",k);getWritableDatabase().insertWithOnConflict("seen",null,v,SQLiteDatabase.CONFLICT_IGNORE);}
    // Import selected original bytes without resetting the monitored folder's starting date.
    boolean importSelected(Uri doc)throws Exception {
        String mime=ctx.getContentResolver().getType(doc);
        if(!Arrays.asList("image/jpeg","image/png","image/webp").contains(mime))throw new IOException("Formato de imagem não suportado.");
        String name="foto."+("image/png".equals(mime)?"png":"image/webp".equals(mime)?"webp":"jpeg");
        try(Cursor c=ctx.getContentResolver().query(doc,new String[]{android.provider.OpenableColumns.DISPLAY_NAME},null,null,null)){
            if(c!=null&&c.moveToFirst()&&!c.isNull(0))name=c.getString(0);
        }
        File dir=new File(ctx.getFilesDir(),"originals");
        if(!dir.exists()&&!dir.mkdirs())throw new IOException("Armazenamento indisponível.");
        File tmp=File.createTempFile("import-",".tmp",dir);
        try{
            MessageDigest sha=MessageDigest.getInstance("SHA-256"),md5=MessageDigest.getInstance("MD5");long n=0;
            try(InputStream in=ctx.getContentResolver().openInputStream(doc);OutputStream out=new FileOutputStream(tmp)){
                if(in==null)throw new IOException("Imagem indisponível.");
                byte[] buf=new byte[65536];int count;
                while((count=in.read(buf))!=-1){n+=count;if(n>MAX_BYTES)throw new IOException("Imagem muito grande.");sha.update(buf,0,count);md5.update(buf,0,count);out.write(buf,0,count);}
            }
            BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeFile(tmp.getPath(),o);
            if(n==0||o.outWidth<=0||o.outHeight<=0||(long)o.outWidth*o.outHeight>60_000_000L)throw new IOException("Imagem inválida ou muito grande.");
            String hash=hex(sha.digest());if(find(hash)!=null)return false;
            File dest=new File(dir,hash);if(!dest.exists()&&!tmp.renameTo(dest))throw new IOException("Não foi possível preservar o original.");
            ContentValues v=new ContentValues();v.put("hash",hash);v.put("md5",hex(md5.digest()));v.put("name",name);v.put("mime",mime);v.put("size",n);v.put("added",System.currentTimeMillis());
            return getWritableDatabase().insertWithOnConflict("photos",null,v,SQLiteDatabase.CONFLICT_IGNORE)!=-1;
        }finally{tmp.delete();}
    }
    static String hex(byte[] a){StringBuilder b=new StringBuilder();for(byte x:a)b.append(String.format(Locale.ROOT,"%02x",x&255));return b.toString();}
    static Bitmap thumb(File f,int target) {
        BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeFile(f.getPath(),o);
        int sample=1;while(Math.max(o.outWidth,o.outHeight)/sample>target*2)sample*=2;
        o.inJustDecodeBounds=false;o.inSampleSize=sample;return BitmapFactory.decodeFile(f.getPath(),o);
    }
    List<Photo> scan() throws Exception {
        ArrayList<Photo> fresh=new ArrayList<>();
        SharedPreferences pref=prefs(ctx);String treeStr=pref.getString("tree","");
        if(treeStr.isEmpty())return fresh;
        Uri tree=Uri.parse(treeStr);
        Uri children=DocumentsContract.buildChildDocumentsUriUsingTree(tree,DocumentsContract.getTreeDocumentId(tree));
        long since=pref.getLong("since",Long.MAX_VALUE), now=System.currentTimeMillis();
        String[] cols={DocumentsContract.Document.COLUMN_DOCUMENT_ID,DocumentsContract.Document.COLUMN_DISPLAY_NAME,DocumentsContract.Document.COLUMN_MIME_TYPE,DocumentsContract.Document.COLUMN_SIZE,DocumentsContract.Document.COLUMN_LAST_MODIFIED};
        ArrayList<String[]> rows=new ArrayList<>();
        try(Cursor c=ctx.getContentResolver().query(children,cols,null,null,null)){
            if(c==null)throw new IOException("Não foi possível ler a pasta escolhida.");
            while(c.moveToNext()){
                String mime=c.getString(2);long size=c.getLong(3),date=c.getLong(4);
                if(!Arrays.asList("image/jpeg","image/png","image/webp").contains(mime)||size<=0||size>MAX_BYTES||date<since||date>now-5000)continue;
                rows.add(new String[]{c.getString(0),c.getString(1),mime,Long.toString(size),Long.toString(date)});
            }
        }
        rows.sort((x,y)->Long.compare(Long.parseLong(y[4]),Long.parseLong(x[4])));
        for(String[] r:rows) {
            if(fresh.size()>=40)break;
            String key=treeStr+"|"+r[0]+"|"+r[3]+"|"+r[4];if(seen(key))continue;
            File dir=new File(ctx.getFilesDir(),"originals");if(!dir.exists()&&!dir.mkdirs())throw new IOException("Armazenamento indisponível.");
            File tmp=File.createTempFile("stage-",".tmp",dir);
            try {
                MessageDigest sha=MessageDigest.getInstance("SHA-256"),md5=MessageDigest.getInstance("MD5");long n=0;
                Uri doc=DocumentsContract.buildDocumentUriUsingTree(tree,r[0]);
                try(InputStream in=ctx.getContentResolver().openInputStream(doc);OutputStream out=new FileOutputStream(tmp)){
                    if(in==null)throw new IOException("Imagem indisponível.");
                    byte[] buf=new byte[65536];int count;
                    while((count=in.read(buf))!=-1){n+=count;if(n>MAX_BYTES)throw new IOException("Imagem muito grande.");sha.update(buf,0,count);md5.update(buf,0,count);out.write(buf,0,count);}
                }
                if(n!=Long.parseLong(r[3]))continue;
                BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeFile(tmp.getPath(),o);
                if(o.outWidth<=0||o.outHeight<=0||(long)o.outWidth*o.outHeight>60_000_000L)continue;
                String hash=hex(sha.digest()),m=hex(md5.digest());File dest=new File(dir,hash);
                Photo existing=find(hash);
                if(existing!=null&&(existing.decision==3||existing.decision==5)){mark(key);continue;}
                if(!dest.exists()&&!tmp.renameTo(dest))throw new IOException("Não foi possível preservar o original.");
                ContentValues v=new ContentValues();v.put("hash",hash);v.put("md5",m);v.put("name",r[1]);v.put("mime",r[2]);v.put("size",n);v.put("added",Long.parseLong(r[4]));
                long inserted=getWritableDatabase().insertWithOnConflict("photos",null,v,SQLiteDatabase.CONFLICT_IGNORE);mark(key);
                if(inserted!=-1){Photo p=find(hash);if(p!=null)fresh.add(p);}
            } finally{tmp.delete();}
        }
        return fresh;
    }
}



