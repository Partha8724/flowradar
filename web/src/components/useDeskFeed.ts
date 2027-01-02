import {useEffect,useState} from "react";
import {apiGet,ApiError} from "../api";

export function useDeskFeed<T>(path:string,delay:number){
  const [state,set]=useState<{path:string;value?:T;error?:string}>({path});
  useEffect(()=>{
    let stop=false,id=0;
    if(!path)return;
    async function tick(){
      try{
        const value=await apiGet<T>(path);
        if(!stop)set({path,value});
      }catch(e){
        if(!stop)set({path,error:e instanceof ApiError&&e.status===402?"Requires a plan with this data.":"Data unavailable · retrying"});
      }finally{if(!stop)id=window.setTimeout(tick,delay)}
    }
    tick();
    return ()=>{stop=true;clearTimeout(id)};
  },[path,delay]);
  return state.path===path?state:{path};
}
