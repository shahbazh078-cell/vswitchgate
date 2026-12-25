# Creates our two VMs in VirtualBox. Run "vagrant up" in this folder.
# Every VM gets a NAT adapter (internet) and a host-only adapter (lab network 192.168.30.0/24).

# the website admin on the VMs gets the same password as on the laptop (ADMIN_PASSWORD in .env)
env_file = File.join(__dir__, ".env")
admin_pass = File.exist?(env_file) ? File.read(env_file)[/^ADMIN_PASSWORD=(.+)$/, 1].to_s.strip : ""

# pack only the files the VMs need (not .env, .venv or node_modules)
if ["up", "provision", "reload"].include?(ARGV[0])
  abort "Put an ADMIN_PASSWORD with 8 or more characters in .env first" if admin_pass.size < 8
  Dir.chdir(__dir__) do
    ok = system("tar", "-czf", "project.tgz", "--exclude=__pycache__",
                "backend/app", "backend/requirements.txt", "sockets", "deploy", ".env.example")
    abort "Could not pack the project files with tar" unless ok
  end
end

UNPACK = "mkdir -p /opt/src && tar -xzf /tmp/project.tgz -C /opt/src"

Vagrant.configure("2") do |config|
  config.vm.box = "bento/ubuntu-24.04"          # Ubuntu Server 24.04, no desktop
  config.vm.boot_timeout = 900
  config.vm.synced_folder ".", "/vagrant", disabled: true
  config.vm.provision "file", source: "project.tgz", destination: "/tmp/project.tgz"

  config.vm.provider "virtualbox" do |vb|
    vb.memory = 1024
    vb.cpus = 1
    vb.linked_clone = true                      # both VMs share one base disk, saves space
  end

  # VM2 first, because Nginx on VM1 needs the backend
  config.vm.define "api" do |api|
    api.vm.hostname = "bscs25130-api"
    api.vm.network "private_network", ip: "192.168.30.20"
    api.vm.provision "shell", env: { "ADMIN_PASS" => admin_pass },
                              inline: "#{UNPACK} && bash /opt/src/deploy/setup-vm2.sh"
  end

  config.vm.define "web" do |web|
    web.vm.hostname = "bscs25130-web"
    web.vm.network "private_network", ip: "192.168.30.10"
    web.vm.provision "shell", inline: <<-SHELL
      grep -q api.lab.local /etc/hosts || echo "192.168.30.20 api.lab.local" >> /etc/hosts
      #{UNPACK} && bash /opt/src/deploy/setup-vm1.sh
    SHELL
  end
end
