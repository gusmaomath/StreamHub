// Leitor de temperatura do processador (AMD Ryzen) para o Stream Hub.
// Só lê um registrador, pelo driver PawnIO. Não escreve nada no processador.
//   StreamHubTemp.exe                                   lê sem parar (tarefa do Windows)
//   StreamHubTemp.exe instalar <modulo> [<instalador>]  pede administrador
//   StreamHubTemp.exe remover                           pede administrador
//   StreamHubTemp.exe testar                            confere a conta, sem tocar no driver
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;

static class StreamHubTemp
{
    const string Tarefa = "Stream Hub Sensor";
    const string HashModulo = "dae74615761b78bdf064dfb3e136252ddcc6fc727d88f14738d0e5800d427a91";
    const string HashPawnIO = "1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032";

    static string ProgramFiles { get { return Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles); } }
    static string Destino { get { return Path.Combine(ProgramFiles, "Stream Hub Sensor"); } }
    static string Biblioteca { get { return Path.Combine(ProgramFiles, @"PawnIO\PawnIOLib.dll"); } }

    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibrary(string caminho);
    [DllImport("PawnIOLib.dll")] static extern int pawnio_open(out IntPtr h);
    [DllImport("PawnIOLib.dll")] static extern int pawnio_load(IntPtr h, byte[] blob, IntPtr tamanho);
    [DllImport("PawnIOLib.dll", CharSet = CharSet.Ansi)]
    static extern int pawnio_execute(IntPtr h, string nome, ulong[] entrada, IntPtr nEntrada, ulong[] saida, IntPtr nSaida, out IntPtr lidos);
    [DllImport("PawnIOLib.dll")] static extern int pawnio_close(IntPtr h);

    static int Main(string[] args)
    {
        try
        {
            string comando = args.Length > 0 ? args[0] : "";
            if (comando == "testar") return Testar();
            if (comando == "instalar" && args.Length >= 2) return Instalar(args[1], args.Length > 2 ? args[2] : null);
            if (comando == "remover") return Remover();
            if (comando == "") return Ler();
            return 2;
        }
        catch (Exception e)
        {
            Console.Error.WriteLine(e.Message);
            return 1;
        }
    }

    // Tctl/Tdie: bits 31..21 em passos de 0,125; com a faixa estendida ligada, desconta 49
    static double Graus(uint bruto)
    {
        double t = (bruto >> 21) * 0.125;
        if ((bruto & 0x80000) != 0 || (bruto & 0x30000) == 0x30000) t -= 49;
        return t;
    }

    static int Testar()
    {
        return Graus(0x7FDB0000) == 78.75 && Graus(0x7BBB0000) == 74.625 && Graus(0x3E800000) == 62.5 ? 0 : 1;
    }

    static void Conferir(int hr, string passo)
    {
        if (hr < 0) throw new IOException(passo + ": 0x" + hr.ToString("X8"));
    }

    // a mesma trava que os outros monitores usam, para ninguém ler o barramento ao mesmo tempo
    static Mutex Trava()
    {
        var regras = new MutexSecurity();
        regras.AddAccessRule(new MutexAccessRule(new SecurityIdentifier(WellKnownSidType.WorldSid, null),
                                                 MutexRights.FullControl, AccessControlType.Allow));
        bool nova;
        try { return new Mutex(false, @"Global\Access_PCI", out nova, regras); }
        catch (UnauthorizedAccessException)
        {
            return Mutex.OpenExisting(@"Global\Access_PCI", MutexRights.Synchronize | MutexRights.Modify);
        }
    }

    static int Ler()
    {
        bool primeiro;
        using (new Mutex(true, @"Global\StreamHubSensor", out primeiro))
        {
            if (!primeiro) return 0;
            string pasta = AppDomain.CurrentDomain.BaseDirectory;
            string arquivo = Path.Combine(pasta, "temp.txt");
            byte[] modulo = File.ReadAllBytes(Path.Combine(pasta, "AMDFamily17.bin"));
            if (Hash(modulo) != HashModulo) throw new IOException("módulo diferente do esperado");
            if (LoadLibrary(Biblioteca) == IntPtr.Zero) throw new IOException("PawnIO não encontrado");
            Mutex trava = Trava();
            IntPtr h = IntPtr.Zero;
            while (true)
            {
                try
                {
                    if (h == IntPtr.Zero)
                    {
                        Conferir(pawnio_open(out h), "abrir");
                        Conferir(pawnio_load(h, modulo, (IntPtr)modulo.Length), "carregar");
                    }
                    var saida = new ulong[1];
                    IntPtr lidos;
                    bool minha;
                    try { minha = trava.WaitOne(500); }
                    catch (AbandonedMutexException) { minha = true; }
                    if (minha)
                    {
                        try { Conferir(pawnio_execute(h, "ioctl_read_smn", new ulong[] { 0x00059800 }, (IntPtr)1, saida, (IntPtr)1, out lidos), "ler"); }
                        finally { trava.ReleaseMutex(); }
                        double t = Graus((uint)saida[0]);
                        if (t > 0 && t < 130)
                            File.WriteAllText(arquivo, t.ToString("0.0", CultureInfo.InvariantCulture));
                    }
                    Thread.Sleep(2000);
                }
                catch (IOException e)
                {
                    Console.Error.WriteLine(e.Message);
                    if (h != IntPtr.Zero) pawnio_close(h);
                    h = IntPtr.Zero;
                    Thread.Sleep(15000);
                }
            }
        }
    }

    static string Hash(byte[] dados)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(dados)).Replace("-", "").ToLowerInvariant();
    }

    // copia para a pasta protegida e confere lá: o que foi conferido é o que será usado
    static void CopiarConferido(string origem, string destino, string hash)
    {
        File.Copy(origem, destino, true);
        if (Hash(File.ReadAllBytes(destino)) != hash)
        {
            File.Delete(destino);
            throw new IOException("arquivo baixado não confere: " + Path.GetFileName(origem));
        }
    }

    static int Rodar(string exe, string argumentos)
    {
        var info = new ProcessStartInfo(exe, argumentos) { UseShellExecute = false, CreateNoWindow = true };
        using (var p = Process.Start(info))
        {
            p.WaitForExit();
            return p.ExitCode;
        }
    }

    static int Agendador(string argumentos)
    {
        return Rodar(Path.Combine(Environment.SystemDirectory, "schtasks.exe"), argumentos);
    }

    static void Parar()
    {
        Agendador("/End /TN \"" + Tarefa + "\"");
        string alvo = Path.Combine(Destino, "StreamHubTemp.exe");
        foreach (var p in Process.GetProcessesByName("StreamHubTemp"))
        {
            try
            {
                if (string.Equals(p.MainModule.FileName, alvo, StringComparison.OrdinalIgnoreCase))
                {
                    p.Kill();
                    p.WaitForExit(5000);
                }
            }
            catch (Exception) { }  // já saiu
        }
    }

    static int Instalar(string modulo, string instaladorPawnIO)
    {
        Parar();
        Directory.CreateDirectory(Destino);  // herda as permissões de Arquivos de Programas
        CopiarConferido(modulo, Path.Combine(Destino, "AMDFamily17.bin"), HashModulo);
        if (!File.Exists(Biblioteca))
        {
            if (instaladorPawnIO == null) throw new IOException("falta o instalador do PawnIO");
            string copia = Path.Combine(Destino, "PawnIO_setup.exe");
            CopiarConferido(instaladorPawnIO, copia, HashPawnIO);
            Rodar(copia, "-install -silent");  // sem janela: o aviso e o aceite são na tela do Stream Hub
            File.Delete(copia);
            if (!File.Exists(Biblioteca)) return 3;  // desistiu de instalar o driver
        }
        string exe = Path.Combine(Destino, "StreamHubTemp.exe");
        File.Copy(Process.GetCurrentProcess().MainModule.FileName, exe, true);
        string xml = Path.Combine(Destino, "tarefa.xml");
        File.WriteAllText(xml,
            "<?xml version=\"1.0\" encoding=\"UTF-16\"?>\n" +
            "<Task version=\"1.2\" xmlns=\"http://schemas.microsoft.com/windows/2004/02/mit/task\">" +
            "<RegistrationInfo><Description>Lê a temperatura do processador para o Stream Hub.</Description></RegistrationInfo>" +
            "<Triggers><BootTrigger><Enabled>true</Enabled></BootTrigger></Triggers>" +
            "<Principals><Principal id=\"a\"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>" +
            "<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" +
            "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>" +
            "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" +
            "<RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure></Settings>" +
            "<Actions Context=\"a\"><Exec><Command>" + exe.Replace("&", "&amp;") + "</Command></Exec></Actions></Task>",
            Encoding.Unicode);
        int erro = Agendador("/Create /F /TN \"" + Tarefa + "\" /XML \"" + xml + "\"");
        File.Delete(xml);
        if (erro != 0) return 4;
        return Agendador("/Run /TN \"" + Tarefa + "\"") == 0 ? 0 : 5;
    }

    // o driver PawnIO fica: outros programas podem usar; sai pelos Aplicativos do Windows
    static int Remover()
    {
        Parar();
        Agendador("/Delete /F /TN \"" + Tarefa + "\"");
        if (Directory.Exists(Destino))
        {
            foreach (string nome in new[] { "StreamHubTemp.exe", "AMDFamily17.bin", "temp.txt", "PawnIO_setup.exe", "tarefa.xml" })
                File.Delete(Path.Combine(Destino, nome));
            if (Directory.GetFileSystemEntries(Destino).Length == 0) Directory.Delete(Destino);
        }
        return 0;
    }
}
