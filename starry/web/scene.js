import * as T from './three.module.js'

const V=(x,y,z)=>new T.Vector3(x,y,z), pi=Math.PI
const ink=0x22292f, dark=0x46515a, steel=0x84909a, snow=0xfafaf5, grey=0xc6ced1, yellow=0xffce00
const boxGeo=new T.BoxGeometry(), tubeGeo=new T.CylinderGeometry(1,1,1,16)
const paints=new Map()
function part(parent,geo,c,x,y,z){
  if(!paints.has(c)) paints.set(c,new T.MeshStandardMaterial({color:c,roughness:.62,metalness:.14,side:T.DoubleSide}))
  const mesh=new T.Mesh(geo,paints.get(c))
  mesh.position.set(x,y,z);mesh.castShadow=mesh.receiveShadow=true
  parent.add(mesh);return mesh
}
function group(parent,x=0,y=0,z=0){
  const g=new T.Group();g.position.set(x,y,z);parent.add(g);return g
}
function box(g,x,y,z,w,h,d,c){
  const b=part(g,boxGeo,c,x,y,z);b.scale.set(w,h,d);return b
}
function tube(g,x,y,z,r,h,c){
  const m=part(g,tubeGeo,c,x,y,z);m.scale.set(r,h,r);return m
}
function ring(g,x,y,z,r,d,c){
  const b=part(g,new T.TorusGeometry(r,d,6,72),c,x,y,z)
  b.rotation.x=pi/2;return b
}
// Batch structural parts by geometry and material. Joints remain separately animated.
function batch(g){
  const bins=new Map()
  for(const m of g.children) if(m.isMesh && !m.isInstancedMesh){
    const key=m.geometry.id+'-'+m.material.id
    if(!bins.has(key)) bins.set(key,[])
    bins.get(key).push(m)
  }
  for(const items of bins.values()) if(items.length>2){
    const m=new T.InstancedMesh(items[0].geometry,items[0].material,items.length)
    items.forEach((obj,i)=>{obj.updateMatrix();m.setMatrixAt(i,obj.matrix);g.remove(obj)})
    m.castShadow=m.receiveShadow=true;g.add(m)
  }
}
function factory(world){
  const units=[],heads=[]
  for(let i=0;i<5;i++){
    const x=(i-2)*2.22,g=group(world,x,0,0)
    units.push(g)
    for(const [y,w,c] of [[-.85,1.93,ink],[-.63,2.06,grey],[-.42,1.83,dark],[-.24,1.9,snow]])
      box(g,0,y,0,w,.21,w,c)
    for(const s of [-1,1]){
      box(g,s*.79,.59,-.6,.19,1.73,.23,dark)
      box(g,s*.79,1.24,-.6,.2,.24,.26,yellow)
      for(let j=0;j<7;j++)box(g,s*.75,-.58,-.54+.18*j,.08,.22,.08,ink)
    }
    const base=g.children.length
    if(i===0){
      for(let k=0;k<3;k++)ring(g,0,.2+k*.31,0,.63-k*.13,.046,dark)
      tube(g,0,.6,0,.11,1.5,yellow)
    }else if(i===1){
      for(let j=0;j<5;j++)box(g,0,.08+j*.21,0,1.24,.1,.96,j===3?yellow:grey).rotation.y=.08*j
    }else if(i===2){
      for(let j=-1;j<=1;j++)for(let k=-1;k<=1;k++){
        const h=.4+.4*(1+Math.cos(j*2+k))
        box(g,j*.45,h/2,k*.45,.36,h,.36,steel)
        box(g,j*.45,h,k*.45,.36,.09,.36,j===k?yellow:snow)
      }
    }else if(i===3){
      for(let j=0;j<3;j++)box(g,0,.12+j*.37,0,1.3-j*.22,.19,1.3-j*.22,j===1?yellow:dark).rotation.y=.78
    }else{
      for(let j=0;j<6;j++){
        box(g,0,.12+j*.24,0,1.35,.21,1.15,j===5?yellow:ink)
        box(g,-.38,.12+j*.24,.58,.42,.052,.02,yellow)
      }
    }
    const parts=g.children.slice(base)
    const head=group(g);heads.push(head)
    for(const part of parts)head.add(part)
    for(let j=0;j<8;j++)box(g,-.73+j*.21,-.41,.94,.13,.099,.02,j<=i?yellow:ink)
    for(const side of [-1,1]){
      box(g,.84*side,-1.12,0,.13,.42,1.4,steel)
      box(g,.84*side,-1.38,0,.29,.11,1.51,ink)
    }
    batch(head);batch(g)
  }
  for(const z of [-.55,.55])box(world,0,-.49,z,11.9,.13,.12,yellow)
  const packet=box(world,0,1.8,0,.32,.32,.32,yellow)
  const deck=box(world,0,-1.5,0,13,.1,4.5,grey)
  deck.material=new T.ShadowMaterial({opacity:.17})
  deck.castShadow=false
  return {units,packet,heads}
}
function orbital(world){
  let ready=false
  const frame=group(world,0,1.1),pieces=[]
  import('./GLTFLoader.js').then(({GLTFLoader})=>new GLTFLoader().loadAsync('./iss.glb')).then(({scene})=>{
    const box=new T.Box3().setFromObject(scene),size=box.getSize(new T.Vector3())
    scene.position.sub(box.getCenter(new T.Vector3()))
    frame.add(scene)
    frame.scale.setScalar(9.65/Math.max(size.x,size.y,size.z))
    frame.rotation.set(.24,-.06,.32)
    scene.updateMatrixWorld(true)
    scene.traverse(mesh=>{
      if(!mesh.isMesh)return
      const pos=mesh.position.clone()
      const center=new T.Box3().setFromObject(mesh).getCenter(new T.Vector3())
      const offset=mesh.parent.worldToLocal(center).sub(mesh.parent.worldToLocal(new T.Vector3())).multiplyScalar(.48)
      pieces.push({mesh,pos,offset})
    })
    ready=true
    window.dispatchEvent(new Event('resize'))
  }).catch(err=>{document.getElementById('perf').textContent='ISS 模型加载失败';console.error(err)})
  return {loaded:()=>ready,step(t,split){
    frame.position.y=1.1+.13*Math.sin(t*.6)
    frame.rotation.y=-.06+.1*Math.sin(t*.15)
    for(const p of pieces)p.mesh.position.copy(p.pos).addScaledVector(p.offset,split)
  }}
}

export function build(node){
  const renderer=new T.WebGLRenderer({alpha:true,antialias:true,powerPreference:'high-performance'})
  node.append(renderer.domElement)
  const scene=new T.Scene(), camera=new T.OrthographicCamera(-10,10,6,-6,.1,110)
  scene.fog=new T.FogExp2(0xf0f2f0,.019)
  const sun=new T.DirectionalLight(0xfff7e9,2.7)
  sun.position.set(-6,12,7);sun.castShadow=true
  Object.assign(sun.shadow.camera,{left:-10,right:10,bottom:-10,top:10})
  sun.shadow.mapSize.set(1536,1536);sun.shadow.bias=-.0005;sun.shadow.normalBias=.02
  const ambient=new T.HemisphereLight(0xf9fcff,0x9daabb,1.85)
  scene.add(sun,ambient)
  const plant=group(scene),orbit=group(scene)
  const {units,packet,heads}=factory(plant)
  const orbitTick=orbital(orbit)
  let angle=0,zoom=1,target=0,tilt=0,drag=null,focus=-1,flow=-1,mode=0,entrance=0,prior=""
  const lines=new T.MeshBasicMaterial({color:ink,wireframe:true,transparent:true,opacity:.32})
  const section=new T.Plane(V(-1,0,0),0)
  const clip=[section]
  let split=0,lighting=''
  const update=()=>{
    if(document.body.dataset.page==='media'){
      renderer.setSize(1,1,false)
      return
    }
    renderer.setPixelRatio(Math.min(devicePixelRatio,mode===1?.8:1.55))
    renderer.setSize(innerWidth,innerHeight)
    renderer.shadowMap.enabled=mode!==1
  }
  update();addEventListener('resize',update)
  node.onpointerdown=e=>{node.setPointerCapture(e.pointerId);drag=[e.clientX,target]}
  node.onpointermove=e=>{
    if(drag)target=drag[1]+(e.clientX-drag[0])*.006
    else tilt=e.clientX/innerWidth-.5
  }
  node.onpointerup=e=>{
    if(!plant.visible||!drag||Math.abs(e.clientX-drag[0])>5)return
    const ray=new T.Raycaster()
    ray.setFromCamera(new T.Vector2(e.clientX/innerWidth*2-1,1-e.clientY/innerHeight*2),camera)
    let item=ray.intersectObjects(units,true)[0]?.object
    while(item&&!units.includes(item))item=item.parent
    if(item)document.querySelector('#steps').children[units.indexOf(item)].click()
  }
  node.onlostpointercapture=()=>drag=null
  node.onwheel=e=>zoom=T.MathUtils.clamp(zoom*Math.exp(-e.deltaY*.001),.72,1.6)
  return {
    loaded:orbitTick.loaded,resize:update,
    reset(){zoom=1;target=0;focus=-1},
    mode(value){mode=value;update()},
    select(i){focus=i},
    step(i,error=false){flow=i;packet.material=paints.get(yellow)
      if(error)packet.material=new T.MeshBasicMaterial({color:0xff5721})
    },
    draw(time,dt,page,view){
      const work=page==='factory', still=mode===2
      renderer.domElement.hidden=page==='archive'
      if(page==='archive')return
      orbit.visible=!work
      plant.visible=work
      if(lighting!==view.light){
        lighting=view.light
        const night=lighting==='night',dusk=lighting==='dusk'
        ambient.intensity=night?1.52:1.85
        ambient.color.set(night?0x88a7c9:0xf9fcff)
        sun.color.set(night?0xcbe2ff:dusk?0xffc381:0xfff7e9)
        sun.position.set(dusk?10:-6,dusk?5:12,7)
        sun.intensity=night?2.45:2.7
        scene.fog.color.set(night?0x172029:dusk?0xf5ddc4:0xf0f2f0)
        lines.color.set(night?snow:ink)
      }
      split=still?Number(view.split):T.MathUtils.damp(split,Number(view.split),7,dt)
      if(orbit.visible)orbitTick.step(time,split)
      section.constant=view.cutAt
      renderer.clippingPlanes=view.cut?clip:[]
      if(view.overview)target=.1
      angle=T.MathUtils.damp(angle,target+(still?0:tilt*.17),8,dt)
      if(prior!==page){entrance=1;prior=page}
      entrance=still?0:T.MathUtils.damp(entrance,0,5,dt)
      const aspect=innerWidth/innerHeight
      const half=(work?Math.max(5,10/aspect):Math.max(5.8,8.9/aspect))*(1+.16*entrance+.16*split+(view.overview?.35:0))/zoom
      const shift=half*aspect*(view.clean?0:work?.35:.414)
      Object.assign(camera,{left:-half*aspect-shift,right:half*aspect-shift,top:half,bottom:-half})
      camera.updateProjectionMatrix()
      const az=angle+entrance*.42+(work?.31:.52)
      camera.position.set(17*Math.sin(az),view.overview?33:work?10:6.7,17*Math.cos(az))
      camera.lookAt(0,work?.28:1.12,0)
      scene.fog.density=work?.01:.018
      units.forEach((u,i)=>{
        heads[i].position.y=T.MathUtils.damp(heads[i].position.y,(focus===i?.92:split*.69)+(flow===i?.24:0),10,dt)
        u.rotation.y=T.MathUtils.damp(u.rotation.y,focus===i?.52:0,8,dt)
      })
      packet.visible=flow>=0
      packet.position.x=T.MathUtils.damp(packet.position.x,(flow-2)*2.22,10,dt)
      packet.position.y=2.6+.13*Math.sin(time*3);packet.rotation.set(time,time,.5)
      scene.overrideMaterial=view.line||entrance>.57?lines:null
      renderer.render(scene,camera)
    }
  }
}
