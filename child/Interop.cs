// SPDX-License-Identifier: AGPL-3.0-only
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Reflection;
class Gen : ITypeLibImporterNotifySink{
 [DllImport("oleaut32.dll",CharSet=CharSet.Unicode,PreserveSig=false)]static extern void LoadTypeLibEx(string file,int mode,out ITypeLib lib);
 public void ReportEvent(ImporterEventKind kind,int code,string msg){}
 public Assembly ResolveRef(object obj){throw new Exception();}
 static void Main(){
  ITypeLib lib;
  LoadTypeLibEx(Environment.SystemDirectory+@"\mstscax.dll",2,out lib);
  var a=new TypeLibConverter().ConvertTypeLibToAssembly(lib,"Rdp.dll",TypeLibImporterFlags.None,new Gen(),null,null,"Rdp",null);
  a.Save("Rdp.dll");
 }
}
