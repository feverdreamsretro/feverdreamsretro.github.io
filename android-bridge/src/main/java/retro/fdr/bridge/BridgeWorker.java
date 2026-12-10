package retro.fdr.bridge;

import android.app.*;
import android.content.*;
import android.os.Build;
import android.graphics.Bitmap;
import androidx.annotation.NonNull;
import androidx.work.*;
import java.util.*;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

public final class BridgeWorker extends Worker {
    public BridgeWorker(@NonNull Context c,@NonNull WorkerParameters p){super(c,p);}
    static void schedule(Context c){
        WorkManager w=WorkManager.getInstance(c);
        w.enqueueUniquePeriodicWork("fdr-periodic",ExistingPeriodicWorkPolicy.KEEP,new PeriodicWorkRequest.Builder(BridgeWorker.class,15,TimeUnit.MINUTES).build());
    }
    static void kick(Context c){
        WorkManager.getInstance(c).enqueueUniqueWork("fdr-now",ExistingWorkPolicy.KEEP,new OneTimeWorkRequest.Builder(BridgeWorker.class).build());
    }
    static void channel(Context c){
        c.getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("fdr_photos","Novas fotografias FDR",NotificationManager.IMPORTANCE_DEFAULT));
    }
    static void notifyPhoto(Context c,Store.Photo p){
        if(Build.VERSION.SDK_INT>=33&&c.checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=android.content.pm.PackageManager.PERMISSION_GRANTED)return;
        channel(c);
        Intent open=new Intent(c,MainActivity.class);open.putExtra("hash",p.hash);
        PendingIntent content=PendingIntent.getActivity(c,p.hash.hashCode(),open,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent[] acts=new PendingIntent[2];
        for(int i=0;i<2;i++){
            Intent a=new Intent(c,DecisionReceiver.class).setData(android.net.Uri.parse("fdr://decision/"+p.hash+"/"+(i+1))).putExtra("hash",p.hash).putExtra("decision",i+1);
            acts[i]=PendingIntent.getBroadcast(c,0,a,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        }
        Notification.Builder b=new Notification.Builder(c,"fdr_photos").setSmallIcon(android.R.drawable.ic_menu_camera)
          .setContentTitle("Publicar esta fotografia?").setContentText(p.name).setContentIntent(content).setAutoCancel(true).setVisibility(Notification.VISIBILITY_PRIVATE)
          .addAction(new Notification.Action.Builder(null,"Sim, publicar no site",acts[0]).build())
          .addAction(new Notification.Action.Builder(null,"Só arquivar",acts[1]).build());
        Bitmap thumb=Store.thumb(p.file(c),400);if(thumb!=null)b.setStyle(new Notification.BigPictureStyle().bigPicture(thumb));
        c.getSystemService(NotificationManager.class).notify(p.hash.hashCode(),b.build());
    }
    @NonNull public Result doWork(){
        Context c=getApplicationContext();
        synchronized(Store.SCAN_LOCK){
            try(Store s=new Store(c)){
                if(Store.prefs(c).getString("tree","").isEmpty())return Result.success();
                for(Store.Photo p:s.scan())notifyPhoto(c,p);
                String email=Store.prefs(c).getString("email","");
                if(email.isEmpty()||!Store.prefs(c).getBoolean("authorized",false)){
                    status(c,"Fotos locais prontas. Conecte o Google Drive.");return Result.success();
                }
                List<Store.Photo> all=s.all();boolean pending=false;
                for(Store.Photo p:all)if(p.master==null||(p.decision==1&&!p.stage.equals("PUBLISHED"))){pending=true;break;}
                if(!pending){status(c,"Acervo sincronizado.");return Result.success();}
                Cloud drive=new Cloud(Cloud.silent(c,email));drive.verifyAccount(email);
                String master=drive.folder("FDR_Master Archive"),queue=drive.folder("FDR_To_Publish"),posted=drive.folder("FDR_Posted");
                List<JSONObject> masters=drive.contents(master),queues=drive.contents(queue),posts=drive.contents(posted);
                Set<String> live=Collections.emptySet();try{live=Cloud.deployed();}catch(Exception ignored){}
                int writes=0;
                for(Store.Photo p:all){
                    if(isStopped()||writes>=20)break;
                    JSONObject m=Cloud.find(masters,p);
                    if(m==null){if(!p.file(c).isFile())throw new java.io.IOException("Original local indisponível.");m=drive.upload(master,p,p.file(c));masters.add(m);writes++;}
                    String mid=m.getString("id");
                    if(p.decision!=1){s.stage(p.hash,"BACKED_UP",mid,null,null);continue;}
                    JSONObject q=Cloud.find(queues,p),z=Cloud.find(posts,p);
                    if(live.contains(p.id())){
                        if(z==null){
                            // Only move the exact queue copy owned by this app; otherwise preserve manual queue files.
                            if(q!=null&&q.optJSONObject("appProperties")!=null&&p.hash.equals(q.optJSONObject("appProperties").optString("fdrBridgeSha256"))){
                                z=drive.move(q.getString("id"),queue,posted,p);queues.remove(q);
                            }else z=drive.copy(mid,posted,p);
                            posts.add(z);writes++;
                        }
                        s.stage(p.hash,"PUBLISHED",mid,q==null?null:q.getString("id"),z.getString("id"));
                    }else{
                        if(q==null){q=drive.copy(mid,queue,p);queues.add(q);writes++;}
                        s.stage(p.hash,"QUEUED",mid,q.getString("id"),null);
                    }
                }
                status(c,"Sincronização concluída. A fila é publicada pelo GitHub; fotos semelhantes podem exigir revisão.");
                return Result.success();
            }catch(Exception e){
                String msg=e.getMessage();status(c,msg==null?"Sincronização interrompida; tente novamente.":msg.substring(0,Math.min(msg.length(),240)));
                return Result.retry();
            }
        }
    }
    static void status(Context c,String s){Store.prefs(c).edit().putString("status",s).putLong("last",System.currentTimeMillis()).apply();}
}
